/*
 * SYNTHETIC parser fixture for Rotorforge: test material only; nothing under tests/fixtures/ enters catalog_data/.
 *
 * Layout: a betaflight/config `config.h` as published for Betaflight 4.5+ boards (configs/<BOARD>/config.h): a licence
 * comment, `#pragma once`, one `#define` per fact, pins written PB6 for the port B pin 6 that the CLI calls B06.
 * Content: the SPBE-SPEEDYBEEF405V4 unified target saved 2026-10-10 (SPBE-SPEEDYBEEF405V4.config in this directory, GPL-3.0)
 * transcribed resource for resource into that notation, plus the timer map, sensor, barometer, OSD and blackbox defines of
 * the layout as placeholders, so that the continuation lines and every boolean the parser reads are exercised. The sensor
 * and barometer names are the layout's examples, not a sourced statement about the board.
 * Not fetched: raw.githubusercontent.com/betaflight/config/{master,HEAD}/configs/SPEEDYBEEF405V4/config.h answered 404 on
 * 2026-11-07 (two plain GETs); the repository's current layout is unknown and must be listed before it becomes a seed.
 */

#pragma once

#define FC_TARGET_MCU     STM32F405

#define BOARD_NAME        SPEEDYBEEF405V4
#define MANUFACTURER_ID   SPBE

#define USE_GYRO
#define USE_GYRO_SPI_ICM42688P
#define USE_ACC
#define USE_ACC_SPI_ICM42688P
#define USE_BARO
#define USE_BARO_DPS310
#define USE_MAX7456
#define USE_SDCARD

#define BEEPER_PIN           PC15
#define MOTOR1_PIN           PB6
#define MOTOR2_PIN           PB7
#define MOTOR3_PIN           PB0
#define MOTOR4_PIN           PB1
#define MOTOR5_PIN           PC8
#define MOTOR6_PIN           PC9
#define MOTOR7_PIN           PB10
#define MOTOR8_PIN           PA15
#define RX_PPM_PIN           PA3
#define RX_PWM1_PIN          PB15
#define LED_STRIP_PIN        PA8
#define UART1_TX_PIN         PA9
#define UART2_TX_PIN         PA2
#define UART3_TX_PIN         PC10
#define UART4_TX_PIN         PA0
#define UART6_TX_PIN         PC6
#define UART1_RX_PIN         PA10
#define UART2_RX_PIN         PA3
#define UART3_RX_PIN         PC11
#define UART4_RX_PIN         PA1
#define UART5_RX_PIN         PD2
#define UART6_RX_PIN         PC7
#define I2C1_SCL_PIN         PB8
#define I2C1_SDA_PIN         PB9
#define LED0_PIN             PC13
#define SPI1_SCK_PIN         PA5
#define SPI2_SCK_PIN         PB13
#define SPI3_SCK_PIN         PB3
#define SPI1_SDI_PIN         PA6
#define SPI2_SDI_PIN         PC2
#define SPI3_SDI_PIN         PB4
#define SPI1_SDO_PIN         PA7
#define SPI2_SDO_PIN         PC3
#define SPI3_SDO_PIN         PB5
#define CAMERA_CONTROL_PIN   PB14
#define ADC_VBAT_PIN         PC0
#define ADC_RSSI_PIN         PC5
#define ADC_CURR_PIN         PC1
#define SDCARD_CS_PIN        PC14
#define PINIO1_PIN           PB11
#define MAX7456_SPI_CS_PIN   PB12
#define GYRO_1_EXTI_PIN      PC4
#define GYRO_1_CS_PIN        PA4

#define TIMER_PIN_MAPPING \
    TIMER_PIN_MAP( 0, PB6 , 2,  0) \
    TIMER_PIN_MAP( 1, PB7 , 2,  0) \
    TIMER_PIN_MAP( 2, PB0 , 2,  0) \
    TIMER_PIN_MAP( 3, PB1 , 2,  0) \
    TIMER_PIN_MAP( 4, PC8 , 2,  0) \
    TIMER_PIN_MAP( 5, PC9 , 2,  0) \
    TIMER_PIN_MAP( 6, PB10, 1,  0) \
    TIMER_PIN_MAP( 7, PA15, 1,  0) \
    TIMER_PIN_MAP( 8, PA8 , 1,  0) \
    TIMER_PIN_MAP( 9, PB14, 1,  0) \
    TIMER_PIN_MAP(10, PB15, 1,  0)

// the default configuration the firmware applies on first boot
#define ADC_INSTANCE ADC1
#define BARO_I2C_INSTANCE (I2CDEV_1)
#define MAG_I2C_INSTANCE (I2CDEV_1)
#define DEFAULT_BLACKBOX_DEVICE     BLACKBOX_DEVICE_SDCARD
#define DEFAULT_CURRENT_METER_SOURCE CURRENT_METER_ADC
#define DEFAULT_VOLTAGE_METER_SOURCE VOLTAGE_METER_ADC
#define BEEPER_INVERTED
#define SDCARD_SPI_INSTANCE SPI3
#define MAX7456_SPI_INSTANCE SPI2
#define PINIO1_CONFIG 129
#define PINIO1_BOX 0
#define GYRO_1_SPI_INSTANCE SPI1
#define GYRO_1_ALIGN CW90_DEG
#define GYRO_1_ALIGN_YAW 900
