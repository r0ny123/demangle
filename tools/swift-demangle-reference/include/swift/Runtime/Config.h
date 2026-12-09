// What swift/Basic/Unreachable.h needs from the runtime's Config.h; see README.md.
#pragma once
#define SWIFT_ALWAYS_INLINE __attribute__((always_inline))
#define SWIFT_RUNTIME_ATTRIBUTE_NORETURN __attribute__((noreturn))
#define SWIFT_RUNTIME_BUILTIN_TRAP __builtin_trap()
