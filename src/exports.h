#pragma once

// These are the only symbols loaded by Python/SQLite. Keep the C ABI on
// Windows and on Mach-O builds compiled with -fvisibility=hidden.
#ifdef _WIN32
#define EU_EXPORT __declspec(dllexport)
#else
#define EU_EXPORT __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
#define API extern "C" EU_EXPORT
#endif
