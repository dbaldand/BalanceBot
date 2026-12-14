#ifndef CONFIG_H
#define CONFIG_H

#include "driver/gpio.h"
#include "driver/i2c_types.h"
#include "driver/ledc.h"
#include "driver/uart.h"

// ============================================================================
// 1. GPIO PIN MAPPING (ESP32-S3 N16R8 Safe GPIOs)
// ============================================================================

// DS5160 Servo PWM Pins (LEDC)
#define PIN_SERVO_1_PWM         GPIO_NUM_4
#define PIN_SERVO_2_PWM         GPIO_NUM_5
#define PIN_SERVO_3_PWM         GPIO_NUM_6   // Spare / 3rd axis

// MPU6050 IMU I2C0 Pins
#define PIN_I2C0_SDA            GPIO_NUM_8
#define PIN_I2C0_SCL            GPIO_NUM_9

// Raspberry Pi 4 UART1 Pins (Reserved for ROS 2 serial link)
#define PIN_RPI_UART_TX         GPIO_NUM_17
#define PIN_RPI_UART_RX         GPIO_NUM_18

// Optional ESP32-CAM Snapshot Trigger
#define PIN_CAM_TRIGGER         GPIO_NUM_10

// ============================================================================
// 2. HARDWARE PERIPHERAL & PROTOCOL SETTINGS
// ============================================================================

// I2C0 Configuration (MPU6050)
#define I2C0_PORT               I2C_NUM_0
#define I2C0_FREQ_HZ            400000       // 400 kHz Fast Mode
#define MPU6050_ADDR_PLATFORM   0x68         // AD0 = GND
#define MPU6050_ADDR_BASE       0x69         // AD0 = 3.3V (optional 2nd IMU)

// LEDC PWM Configuration (DS5160 Digital Servos)
#define SERVO_LEDC_MODE         LEDC_LOW_SPEED_MODE
#define SERVO_LEDC_TIMER        LEDC_TIMER_0
#define SERVO_LEDC_RES          LEDC_TIMER_14_BIT   // 0 .. 16383 ticks
#define SERVO_PWM_FREQ_HZ       200                 // 200 Hz (5000 us period)

#define SERVO_MIN_PULSE_US      500                 // 0 degrees
#define SERVO_MAX_PULSE_US      2500                // 180 degrees (or 270 deg depending on variant)
#define SERVO_NEUTRAL_ANGLE_DEG 90.0f               // Horizontal level position

// UART1 Configuration (Raspberry Pi Bridge)
#define RPI_UART_PORT           UART_NUM_1
#define RPI_UART_BAUD_RATE      115200
#define RPI_UART_RX_BUF_SIZE    1024
#define RPI_UART_TX_BUF_SIZE    1024
#define RPI_UART_QUEUE_SIZE     20

// ============================================================================
// 3. FREERTOS TASK FREQUENCIES, STACKS & PRIORITIES
// ============================================================================

// Core Assignments
#define CORE_COMM               0            // Core 0: UART RX/TX & system tasks
#define CORE_CONTROL            1            // Core 1: Deterministic IMU, PID & Watchdog

// Loop Periods (ms)
#define IMU_TASK_PERIOD_MS      10           // 100 Hz
#define PID_TASK_PERIOD_MS      10           // 100 Hz
#define UART_TX_PERIOD_MS       50           // 20 Hz
#define WATCHDOG_PERIOD_MS      50           // 20 Hz

// Task Priorities (Higher number = higher priority)
#define PRIO_WATCHDOG           6
#define PRIO_IMU_ACQ            5
#define PRIO_SERVO_PID          4
#define PRIO_UART_RX            3
#define PRIO_UART_TX            2

// Stack Sizes (bytes)
#define STACK_SIZE_CONTROL      4096
#define STACK_SIZE_COMM         4096

// ============================================================================
// 4. PID & SAFETY THRESHOLDS
// ============================================================================

// Initial PID Gains (Tune during Stage 3 closed-loop testing)
#define PID_ROLL_KP             1.20f
#define PID_ROLL_KI             0.05f
#define PID_ROLL_KD             0.08f

#define PID_PITCH_KP            1.20f
#define PID_PITCH_KI            0.05f
#define PID_PITCH_KD            0.08f

#define PID_INTEGRAL_LIMIT      25.0f        // Anti-windup clamp (degrees)
#define PID_OUTPUT_LIMIT_DEG    45.0f        // Max servo correction deflection (+/- deg)

// Complementary Filter Alpha (Gyro weight vs Accel weight)
#define COMP_FILTER_ALPHA       0.98f

// Safety Watchdog Limits
#define MAX_SAFE_TILT_DEG       40.0f        // Trigger emergency neutral lock if exceeded
#define IMU_TIMEOUT_MS          100          // Trigger fault if no valid IMU read for 100 ms

#endif // CONFIG_H