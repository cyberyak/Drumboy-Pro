/* Crash record and watchdogs: see crash_log.h. Firmware only (the simulator has stand-ins in
   Simulator/src/sim_cpu.cpp). */

#include "crash_log.h"

#include <stddef.h>

#include "main.h"

/* Private define ------------------------------------------------------------*/

#define CRASH_MAGIC 0x43524C31UL /* "CRL1" */

/* The main loop has not come round for this long: a hang. The longest waits on purpose in one pass
   are a few seconds (2 s alerts in a row); SD work feeds the watchdogs itself. */
#define kWatchdogHangMs 20000UL

/* IWDG1: LSI 32 kHz / 256 = 125 Hz, reload 4095: about 32.8 s, the longest it can do */
#define kWatchdogPrescaler 6UL
#define kWatchdogReload 0x0FFFUL

/* The main stack lives in RAM_D1 (STM32H723ZGTX_FLASH.ld: _estack is its end) */
#define kStackRegionStart 0x24000000UL
extern uint32_t _estack;

/* Private typedef -----------------------------------------------------------*/

typedef struct {
  uint32_t magic;    /* written last: a record cut off by the restart is not valid */
  CrashInfo info;
  uint32_t check;    /* ~(magic ^ every word of info) */
  uint32_t flush[3]; /* dummy writes after the record: a reset drops the last write to each half of
                        the DTCM (found with the bootloader's own record, Boot main.cpp) */
} CrashRecord;

/* Private variables ---------------------------------------------------------*/

/* .DTCMRAM is NOLOAD and outside the range the start-up code zero-fills, so this survives a restart.
   The bootloaders keep their data and stack in RAM_D1 (V2.00 also the last 32 bytes of the DTCM, far
   above this). After power-on it holds noise, which magic and check reject. */
__attribute__((section(".DTCMRAM"))) static volatile CrashRecord crashRecord;

static CrashInfo lastCrash;
static uint8_t lastCrashFound = 0;

static volatile uint32_t watchdogArmed = 0;
static volatile uint32_t watchdogIdleMs = 0;

/* Private functions ---------------------------------------------------------*/

static uint32_t record_check(void)
{
  return ~(CRASH_MAGIC ^ crashRecord.info.kind ^ crashRecord.info.pc ^ crashRecord.info.lr ^
           crashRecord.info.cfsr ^ crashRecord.info.hfsr ^ crashRecord.info.addr ^ crashRecord.info.count);
}

static int record_valid(void)
{
  return (crashRecord.magic == CRASH_MAGIC) && (crashRecord.check == record_check()) &&
         (crashRecord.info.kind > CRASH_NONE) && (crashRecord.info.kind < CRASH_KINDS) &&
         (crashRecord.info.count > 0U);
}

static void record_flush(void)
{
  __DSB();
  for (uint8_t i = 0; i < 3U; i++)
  {
    crashRecord.flush[i] = 0U;
  }
  __DSB();
}

static void record_store(uint32_t kind, uint32_t pc, uint32_t lr)
{
  if (record_valid())
  {
    /* The crash before this one has not been read yet (the unit restarts again before crash_take):
       keep it, the first one is the cause, and count this one */
    if (crashRecord.info.count < 0xFFFFFFFFUL)
    {
      crashRecord.info.count++;
    }
    crashRecord.check = record_check();
    record_flush();
    return;
  }

  const uint32_t cfsr = SCB->CFSR;

  crashRecord.magic = 0U;
  crashRecord.info.kind = kind;
  crashRecord.info.pc = pc;
  crashRecord.info.lr = lr;
  crashRecord.info.cfsr = cfsr;
  crashRecord.info.hfsr = SCB->HFSR;
  if (cfsr & SCB_CFSR_BFARVALID_Msk)
  {
    crashRecord.info.addr = SCB->BFAR;
  }
  else if (cfsr & SCB_CFSR_MMARVALID_Msk)
  {
    crashRecord.info.addr = SCB->MMFAR;
  }
  else
  {
    crashRecord.info.addr = 0U;
  }
  crashRecord.info.count = 1U;
  crashRecord.check = record_check();
  crashRecord.magic = CRASH_MAGIC;
  record_flush();
}

static int frame_valid(const uint32_t* frame)
{
  const uint32_t address = (uint32_t)frame;
  return ((address & 3U) == 0U) && (address >= kStackRegionStart) && ((address + 32U) <= (uint32_t)&_estack);
}

/* Exported functions --------------------------------------------------------*/

void crash_reset(uint32_t kind, uint32_t pc, uint32_t lr)
{
  __disable_irq();
  /* The I2S DMA first: the codec then gets silence instead of the last block over and over */
  DMA1_Stream2->CR &= ~DMA_SxCR_EN;
  DMA1_Stream3->CR &= ~DMA_SxCR_EN;
  record_store(kind, pc, lr);
  NVIC_SystemReset();
  while (1)
  {
  }
}

/* The stack frame of an exception: r0-r3, r12, lr, pc, xpsr. A broken stack pointer gives a frame
   outside the stack: the kind is still recorded, without an address. */
__attribute__((used)) void crash_fault(uint32_t* frame, uint32_t kind)
{
  uint32_t pc = 0U;
  uint32_t lr = 0U;

  if (frame_valid(frame))
  {
    lr = frame[5];
    pc = frame[6];
  }
  crash_reset(kind, pc, lr);
}

int crash_take(CrashInfo* out)
{
  const uint32_t flags = RCC->RSR;
  RCC->RSR |= RCC_RSR_RMVF; /* or an old watchdog flag would be reported again after a later reset */

  int found = 0;
  if (record_valid())
  {
    lastCrash = crashRecord.info;
    found = 1;
  }
  else if (flags & RCC_RSR_IWDG1RSTF)
  {
    lastCrash.kind = CRASH_WATCHDOG;
    lastCrash.pc = 0U;
    lastCrash.lr = 0U;
    lastCrash.cfsr = 0U;
    lastCrash.hfsr = 0U;
    lastCrash.addr = 0U;
    lastCrash.count = 1U;
    found = 1;
  }

  crashRecord.magic = 0U;
  record_flush();

  lastCrashFound = (uint8_t)found;
  if (found && (out != NULL))
  {
    *out = lastCrash;
  }
  return found;
}

const CrashInfo* crash_last(void)
{
  return lastCrashFound ? &lastCrash : NULL;
}

void watchdog_start(void)
{
  /* Stopped while a debugger holds the core (no effect without one) */
  DBGMCU->APB4FZ1 |= DBGMCU_APB4FZ1_DBG_IWDG1;

  IWDG1->KR = 0x0000CCCCUL; /* start; this also switches the LSI on. It cannot be stopped again, only a reset does */
  IWDG1->KR = 0x00005555UL; /* allow PR / RLR */
  IWDG1->PR = kWatchdogPrescaler;
  IWDG1->RLR = kWatchdogReload;
  const uint32_t t0 = HAL_GetTick();
  while ((IWDG1->SR != 0U) && ((HAL_GetTick() - t0) < 100U))
  {
  }
  IWDG1->KR = 0x0000AAAAUL;

  watchdogIdleMs = 0U;
  watchdogArmed = 1U;
}

void watchdog_feed(void)
{
  watchdogIdleMs = 0U;
  IWDG1->KR = 0x0000AAAAUL; /* no effect before watchdog_start */
}

void watchdog_tick(const uint32_t* frame)
{
  if (!watchdogArmed)
  {
    return;
  }
  if (++watchdogIdleMs < kWatchdogHangMs)
  {
    return;
  }

  uint32_t pc = 0U;
  uint32_t lr = 0U;
  if (frame_valid(frame))
  {
    lr = frame[5];
    pc = frame[6];
  }
  crash_reset(CRASH_HANG, pc, lr);
}
