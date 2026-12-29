// Interrupt model and CPU intrinsics (declared in Simulator/hal/core_cm7.h).
//
// The firmware's main loop runs on its own thread; interrupt sources (timers,
// audio, EXTI from the panel) run their HAL callbacks on other threads through
// sim::runIsr(). One recursive "interrupt" mutex makes this behave like a
// single core: an ISR holds it while it runs, and __disable_irq() /
// __set_PRIMASK(1) on the main thread take it, so masked sections still keep
// interrupts out. Inside an ISR the mask calls only track the flag.

#include <mutex>
#include <thread>

#include "core_cm7.h"
#include "crash_log.h"
#include "sim.h"

namespace sim {

static std::recursive_mutex irqMutex;
static thread_local int isrDepth = 0;                           // > 0 while this thread runs an ISR
static thread_local bool isrMasked = false;                     // PRIMASK as seen inside the ISR
static thread_local bool threadMasked = false;                  // This (non-ISR) thread holds the lock via PRIMASK
static thread_local uint32_t isrNumber = 0;                     // IPSR: exception number of the running ISR
static const uint32_t kUnknownException = 0x1FF;                // An ISR whose source did not say which IRQ it is

void runIsr(const std::function<void()>& handler, int irq) {
    std::lock_guard<std::recursive_mutex> lock(irqMutex);
    isrDepth++;
    bool savedMask = isrMasked;
    uint32_t savedNumber = isrNumber;
    isrNumber = (irq >= 0) ? static_cast<uint32_t>(irq) + 16U : kUnknownException;
    handler();
    isrNumber = savedNumber;
    isrMasked = savedMask;
    isrDepth--;
}

void lockInterrupts() { irqMutex.lock(); }
void unlockInterrupts() { irqMutex.unlock(); }

}  // namespace sim

using namespace sim;

extern "C" {

uint32_t sim_fpscr = 0;

void __disable_irq(void) {
    if (isrDepth) {
        isrMasked = true;
    } else if (!threadMasked) {
        irqMutex.lock();
        threadMasked = true;
    }
}

void __enable_irq(void) {
    if (isrDepth) {
        isrMasked = false;
    } else if (threadMasked) {
        threadMasked = false;
        irqMutex.unlock();
    }
}

uint32_t __get_IPSR(void) { return isrDepth ? isrNumber : 0U; }

uint32_t __get_PRIMASK(void) { return (isrDepth ? isrMasked : threadMasked) ? 1U : 0U; }

void __set_PRIMASK(uint32_t priMask) {
    if (priMask & 1U) {
        __disable_irq();
    } else {
        __enable_irq();
    }
}

void __WFI(void) { std::this_thread::yield(); }
void __WFE(void) { std::this_thread::yield(); }

void NVIC_SystemReset(void) { sim::restart(); }

// stm32h7xx_it.c is not built here: its fault path (stop the audio DMA, reset) is a plain restart
void faultReset(void) { sim::restart(); }

// Core/Src/crash_log.c is not built here either: no crash record, no watchdogs
int crash_take(CrashInfo*) { return 0; }
const CrashInfo* crash_last(void) { return nullptr; }
void watchdog_start(void) {}
void watchdog_feed(void) {}

}  // extern "C"
