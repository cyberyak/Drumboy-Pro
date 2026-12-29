/* Crash record and watchdogs (2026-12-29).

   The fault path was already here (faultReset: stop the audio DMA, restart the unit). This adds:

   1. A record of why the unit restarted: the kind, the address the program was at and the fault
      registers. It is kept in DTCM memory that neither the start-up code nor a bootloader touches,
      and read once at the next start (crash_take). main.cpp appends it to System/Crash.log on the
      SD card, GLOBAL · ABOUT shows it until the power goes off.

   2. Two watchdogs for a hang, which no fault handler sees:
      - software, counted in SysTick (preempt priority 0, above the keypad I2C and its DMA): the
        main loop has not come round for kWatchdogHangMs. SysTick knows where the program was
        (the interrupted PC), so the record names the place, then the unit restarts.
      - hardware, IWDG1, about 32 s: restarts the unit when even SysTick cannot run (interrupts
        masked, a priority 0 handler stuck, a lock-up). It leaves only a reset flag. Bootloader
        V2.00 clears the reset flags before the application starts, so with it this case restarts
        the unit without a record; the bootloader source before it (V1.10) does not touch them.

   Both start after Controller::initialize (the SD scan there may take long) and never in the
   hardware test. The main loop feeds them once a pass, the SD driver once per read or write, so
   a long file operation is not taken for a hang.

   Ideas from MiguelMoraleja/Drumboy-Pro (a9f052b2, 4217bae8) and
   daupuck/Drumboy-Pro-Moffe-Edition (crash_log.c), both MIT. Not confirmed on a device yet. */

#ifndef __CRASH_LOG_H__
#define __CRASH_LOG_H__

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The fault handlers in stm32h7xx_it.c pass kinds 1 to 5 as numbers from assembly */
typedef enum {
  CRASH_NONE = 0,
  CRASH_HARDFAULT = 1,
  CRASH_MEMMANAGE = 2,
  CRASH_BUSFAULT = 3,
  CRASH_USAGEFAULT = 4,
  CRASH_NMI = 5,      /* clock security: HSE lost */
  CRASH_ERROR = 6,    /* Error_Handler: a failed init; pc is the caller */
  CRASH_HANG = 7,     /* software watchdog: pc is where the program was */
  CRASH_WATCHDOG = 8, /* hardware watchdog reset: no address */
  CRASH_KINDS
} CrashKind;

typedef struct {
  uint32_t kind;  /* CrashKind */
  uint32_t pc;    /* program counter at the crash, 0 if unknown */
  uint32_t lr;    /* link register there, 0 if unknown */
  uint32_t cfsr;  /* SCB->CFSR */
  uint32_t hfsr;  /* SCB->HFSR */
  uint32_t addr;  /* BFAR or MMFAR when the fault registers mark one valid, else 0 */
  uint32_t count; /* crash restarts in a row before this record was read */
} CrashInfo;

static inline const char* crash_kindName(uint32_t kind)
{
  switch (kind) {
    case CRASH_HARDFAULT:  return "HARD FAULT";
    case CRASH_MEMMANAGE:  return "MEM FAULT";
    case CRASH_BUSFAULT:   return "BUS FAULT";
    case CRASH_USAGEFAULT: return "USAGE FAULT";
    case CRASH_NMI:        return "CLOCK LOST";
    case CRASH_ERROR:      return "INIT ERROR";
    case CRASH_HANG:       return "HANG";
    case CRASH_WATCHDOG:   return "WATCHDOG";
    default:               return "UNKNOWN";
  }
}

/* Fault handlers: frame is the exception stack frame. Records and restarts, does not return. */
void crash_fault(uint32_t* frame, uint32_t kind) __attribute__((noreturn));

/* Records kind / pc / lr, stops the audio DMA and restarts the unit. Does not return. */
void crash_reset(uint32_t kind, uint32_t pc, uint32_t lr) __attribute__((noreturn));

/* Once at start-up: 1 and *out filled if the last run ended in a crash restart. Clears the record
   and the reset flags. */
int crash_take(CrashInfo* out);

/* What crash_take found at this start-up, or NULL. */
const CrashInfo* crash_last(void);

void watchdog_start(void);
void watchdog_feed(void);

/* SysTick, every millisecond: frame is the stack frame of what SysTick interrupted. */
void watchdog_tick(const uint32_t* frame);

#ifdef __cplusplus
}
#endif

#endif /* __CRASH_LOG_H__ */
