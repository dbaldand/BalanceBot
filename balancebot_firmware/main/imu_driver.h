#ifndef IMU_DRIVER_H
#define IMU_DRIVER_H

#include "esp_err.h"
#include <stdbool.h>
#include <stdint.h>

typedef struct {
    float roll_deg;         // Filtered roll angle (degrees)
    float pitch_deg;        // Filtered pitch angle (degrees)
    float gyro_x_dps;       // Angular velocity around X (deg/s)
    float gyro_y_dps;       // Angular velocity around Y (deg/s)
    float gyro_z_dps;       // Angular velocity around Z (deg/s)
    int64_t timestamp_us;   // Monotonic timestamp of successful read (us)
    bool valid;             // True if last I2C read succeeded
} ImuData_t;

/**
 * @brief Initializes I2C0 master bus and wakes up the platform MPU6050.
 */
esp_err_t imu_driver_init(void);

/**
 * @brief Reads accelerometer & gyroscope registers and updates Complementary Filter.
 * @param dt_sec Time step since last call in seconds (e.g., 0.01f for 100 Hz).
 * @param out_data Pointer to output ImuData_t struct.
 */
esp_err_t imu_driver_read(float dt_sec, ImuData_t *out_data);

#endif // IMU_DRIVER_H