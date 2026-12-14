#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <assert.h>

// ============================================================================
// 1. FRAMING & PACKET CONSTANTS
// ============================================================================

#define TELEMETRY_START_BYTE    0xAA    // ESP32-S3 -> Raspberry Pi
#define COMMAND_START_BYTE      0x55    // Raspberry Pi -> ESP32-S3

// Status Bitmasks (TelemetryPacket_t.status_flags)
#define STATUS_OK               0x00
#define STATUS_IMU_TIMEOUT      (1 << 0)  // Bit 0: MPU6050 I2C read failure/timeout
#define STATUS_EXCESS_TILT      (1 << 1)  // Bit 1: Platform tilt exceeded MAX_SAFE_TILT_DEG
#define STATUS_EMERGENCY_STOP   (1 << 2)  // Bit 2: Servos locked to safe neutral position
#define STATUS_CMD_ACTIVE       (1 << 3)  // Bit 3: External setpoint from RPi active

// Operating Modes (CommandPacket_t.mode)
typedef enum {
    MODE_LEVEL_HOLD     = 0,    // Maintain 0 deg horizontal level regardless of setpoint
    MODE_TRACK_SETPOINT = 1,    // Track target_roll and target_pitch from Raspberry Pi
    MODE_SAFE_NEUTRAL   = 2     // Disable PID and lock servos to neutral 90 deg
} ControlMode_t;

// ============================================================================
// 2. BINARY UART PACKET DEFINITIONS (1-BYTE ALIGNED)
// ============================================================================

// ESP32-S3 -> Raspberry Pi (Total: 19 bytes)
typedef struct __attribute__((packed)) {
    uint8_t start_byte;         // Byte 0: Must be TELEMETRY_START_BYTE (0xAA)
    float   roll;               // Bytes 1..4: Filtered platform roll (deg)
    float   pitch;              // Bytes 5..8: Filtered platform pitch (deg)
    float   angular_vel_x;      // Bytes 9..12: Gyro X rate (deg/s)
    float   angular_vel_y;      // Bytes 13..16: Gyro Y rate (deg/s)
    uint8_t status_flags;       // Byte 17: Bitmask of STATUS_* flags
    uint8_t crc8;               // Byte 18: CRC-8 computed over bytes [0..17]
} TelemetryPacket_t;

// Raspberry Pi -> ESP32-S3 (Total: 11 bytes)
typedef struct __attribute__((packed)) {
    uint8_t start_byte;         // Byte 0: Must be COMMAND_START_BYTE (0x55)
    float   target_roll;        // Bytes 1..4: Desired roll angle (deg)
    float   target_pitch;       // Bytes 5..8: Desired pitch angle (deg)
    uint8_t mode;               // Byte 9: ControlMode_t value
    uint8_t crc8;               // Byte 10: CRC-8 computed over bytes [0..9]
} CommandPacket_t;

// Compile-time size verification to catch architecture padding issues early
static_assert(sizeof(TelemetryPacket_t) == 19, "TelemetryPacket_t size mismatch!");
static_assert(sizeof(CommandPacket_t) == 11, "CommandPacket_t size mismatch!");

// ============================================================================
// 3. CRC-8 CALCULATION & VALIDATION HELPERS (Polynomial 0x07)
// ============================================================================

static inline uint8_t protocol_calc_crc8(const uint8_t *data, size_t len) {
    uint8_t crc = 0x00;
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (uint8_t bit = 0; bit < 8; bit++) {
            if (crc & 0x80) {
                crc = (uint8_t)((crc << 1) ^ 0x07);
            } else {
                crc <<= 1;
            }
        }
    }
    return crc;
}

static inline void protocol_finalize_telemetry(TelemetryPacket_t *pkt) {
    pkt->start_byte = TELEMETRY_START_BYTE;
    pkt->crc8 = protocol_calc_crc8((const uint8_t *)pkt, sizeof(TelemetryPacket_t) - 1);
}

static inline bool protocol_validate_command(const CommandPacket_t *pkt) {
    if (pkt->start_byte != COMMAND_START_BYTE) {
        return false;
    }
    uint8_t expected_crc = protocol_calc_crc8((const uint8_t *)pkt, sizeof(CommandPacket_t) - 1);
    return (pkt->crc8 == expected_crc);
}

#endif // PROTOCOL_H