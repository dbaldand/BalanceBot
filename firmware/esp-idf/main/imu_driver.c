#include "imu_driver.h"
#include "config.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_timer.h"
#include <math.h>

static const char *TAG = "IMU_DRIVER";

// MPU6050 Register Map & Scale Factors
#define MPU6050_REG_PWR_MGMT_1      0x6B
#define MPU6050_REG_ACCEL_CONFIG    0x1C
#define MPU6050_REG_GYRO_CONFIG     0x1B
#define MPU6050_REG_ACCEL_XOUT_H    0x3B

#define ACCEL_SCALE_2G              16384.0f    // LSB/g for +/- 2g
#define GYRO_SCALE_250DPS           131.0f      // LSB/(deg/s) for +/- 250 deg/s
#define RAD_TO_DEG                  57.2957795f

static i2c_master_bus_handle_t s_i2c_bus = NULL;
static i2c_master_dev_handle_t s_mpu_dev = NULL;

static float s_est_roll = 0.0f;
static float s_est_pitch = 0.0f;
static bool s_filter_initialized = false;

esp_err_t imu_driver_init(void) {
    // 1. Configure I2C0 Master Bus
    i2c_master_bus_config_t bus_cfg = {
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .i2c_port = I2C0_PORT,
        .scl_io_num = PIN_I2C0_SCL,
        .sda_io_num = PIN_I2C0_SDA,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    esp_err_t err = i2c_new_master_bus(&bus_cfg, &s_i2c_bus);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to create I2C bus: %s", esp_err_to_name(err));
        return err;
    }

    // 2. Attach Platform MPU6050 (0x68) at 400 kHz
    i2c_device_config_t dev_cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = MPU6050_ADDR_PLATFORM,
        .scl_speed_hz = I2C0_FREQ_HZ,
    };
    err = i2c_master_bus_add_device(s_i2c_bus, &dev_cfg, &s_mpu_dev);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Failed to add MPU6050 device: %s", esp_err_to_name(err));
        return err;
    }

    // 3. Wake up MPU6050 (clear sleep bit in PWR_MGMT_1)
    uint8_t wake_cmd[2] = {MPU6050_REG_PWR_MGMT_1, 0x00};
    err = i2c_master_transmit(s_mpu_dev, wake_cmd, sizeof(wake_cmd), 50);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "MPU6050 wake-up failed (check SDA/SCL/3V3): %s", esp_err_to_name(err));
        return err;
    }

    // 4. Set +/- 2g accelerometer and +/- 250 deg/s gyroscope ranges
    uint8_t accel_cfg[2] = {MPU6050_REG_ACCEL_CONFIG, 0x00};
    uint8_t gyro_cfg[2]  = {MPU6050_REG_GYRO_CONFIG, 0x00};
    i2c_master_transmit(s_mpu_dev, accel_cfg, sizeof(accel_cfg), 50);
    i2c_master_transmit(s_mpu_dev, gyro_cfg, sizeof(gyro_cfg), 50);

    s_filter_initialized = false;
    ESP_LOGI(TAG, "MPU6050 initialized on I2C0 (SDA=%d, SCL=%d)", PIN_I2C0_SDA, PIN_I2C0_SCL);
    return ESP_OK;
}

esp_err_t imu_driver_read(float dt_sec, ImuData_t *out_data) {
    if (out_data == NULL || s_mpu_dev == NULL) {
        return ESP_ERR_INVALID_ARG;
    }

    uint8_t reg = MPU6050_REG_ACCEL_XOUT_H;
    uint8_t raw[14] = {0};

    // Burst-read 14 bytes: Accel (6) + Temp (2) + Gyro (6)
    esp_err_t err = i2c_master_transmit_receive(s_mpu_dev, &reg, 1, raw, sizeof(raw), 20);
    if (err != ESP_OK) {
        out_data->valid = false;
        return err;
    }

    int16_t ax_raw = (int16_t)((raw[0] << 8) | raw[1]);
    int16_t ay_raw = (int16_t)((raw[2] << 8) | raw[3]);
    int16_t az_raw = (int16_t)((raw[4] << 8) | raw[5]);

    int16_t gx_raw = (int16_t)((raw[8] << 8) | raw[9]);
    int16_t gy_raw = (int16_t)((raw[10] << 8) | raw[11]);
    int16_t gz_raw = (int16_t)((raw[12] << 8) | raw[13]);

    float ax = (float)ax_raw / ACCEL_SCALE_2G;
    float ay = (float)ay_raw / ACCEL_SCALE_2G;
    float az = (float)az_raw / ACCEL_SCALE_2G;

    float gx = (float)gx_raw / GYRO_SCALE_250DPS;
    float gy = (float)gy_raw / GYRO_SCALE_250DPS;
    float gz = (float)gz_raw / GYRO_SCALE_250DPS;

    // Accelerometer tilt angles (degrees)
    float accel_roll  = atan2f(ay, az) * RAD_TO_DEG;
    float accel_pitch = atan2f(-ax, sqrtf(ay * ay + az * az)) * RAD_TO_DEG;

    // Initialize filter directly to accelerometer angle on first valid sample
    if (!s_filter_initialized) {
        s_est_roll = accel_roll;
        s_est_pitch = accel_pitch;
        s_filter_initialized = true;
    } else {
        s_est_roll  = COMP_FILTER_ALPHA * (s_est_roll + gx * dt_sec) + (1.0f - COMP_FILTER_ALPHA) * accel_roll;
        s_est_pitch = COMP_FILTER_ALPHA * (s_est_pitch + gy * dt_sec) + (1.0f - COMP_FILTER_ALPHA) * accel_pitch;
    }

    out_data->roll_deg     = s_est_roll;
    out_data->pitch_deg    = s_est_pitch;
    out_data->gyro_x_dps   = gx;
    out_data->gyro_y_dps   = gy;
    out_data->gyro_z_dps   = gz;
    out_data->timestamp_us = esp_timer_get_time();
    out_data->valid        = true;

    return ESP_OK;
}