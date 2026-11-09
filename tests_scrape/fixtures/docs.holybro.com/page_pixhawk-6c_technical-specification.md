> For the complete documentation index, see [llms.txt](https://docs.holybro.com/llms.txt). Markdown versions of documentation pages are available by appending `.md` to page URLs; this page is available as [Markdown](https://docs.holybro.com/autopilot/pixhawk-6c/technical-specification.md).

# Technical Specification

### **Processors & Sensors**

* FMU Processor: STM32H743&#x20;
  * 32 Bit Arm® Cortex®-M7, 480MHz, 2MB memory, 1MB SRAM&#x20;
* IO Processor: STM32F103
  * &#x20;32 Bit Arm® Cortex®-M3, 72MHz, 64KB SRAM&#x20;
* On-board sensors&#x20;
  * &#x20;Accel/Gyro: ICM-42688-P&#x20;
  * Accel/Gyro: BMI088 (BMI055 discontinued due to the end of production of the sensor)
  * Mag: IST8310&#x20;
  * Barometer: MS5611

### **Electrical data**

* Voltage Ratings:
  * Max input voltage: 6V
  * USB Power Input: 4.75\~5.25V
  * Servo Rail Input: 0\~36V
* Current Ratings:
  * Telem1 + GPS2 Max output current limiter: 1.5A
  * All other ports combined output current limiter: 1.5A

### **Mechanical data**

* Dimensions: 84.8 \* 44 \* 12.4 mm
* Weight (Aluminum Case): 59.3g
* Weight (Plastic Case): 34.6g

### **Interfaces**

* 16- PWM servo outputs (8 from IO, 8 from FMU) with hardware switchable 3.3V or 5V signal mode
* 3 general purpose serial ports
  * Telem1 - Full flow control, separate 1.5A current limit
  * Telem2 - Full flow control
  * Telem3
* 2 GPS ports
  * GPS1 - Full GPS port (GPS plus safety switch)
  * GPS2 - Basic GPS port
* 1 I2C port
  * Supports dedicated I2C calibration EEPROM located on the sensor module
* 2 CAN Buses
* 2 Debug port
  * FMU Debug
  * I/O Debug
* Dedicated R/C input for Spektrum / DSM and S.BUS, CPPM, analog / PWM RSSI
* Dedicated S.BUS output
* 2 Power input ports (Analog)

### Other Characteristics

* Operating temperature: -25 \~ 85°c


---

# Agent Instructions
This documentation is published with GitBook. GitBook is the documentation platform designed so that both humans and AI agents can read, navigate, and reason over technical content effectively. Learn more at gitbook.com.

## Querying This Documentation
If you need additional information that is not directly available in this page, you can query the documentation by asking a question.

Perform an HTTP GET request on the following URL with the `ask` and `goal` query parameters:

```
GET https://docs.holybro.com/autopilot/pixhawk-6c/technical-specification.md?ask=<question>&goal=<user_goal>
```

`ask` is the immediate question: it should be specific, self-contained, and written in natural language.
`goal` is what the user is ultimately trying to achieve, the reason they need the answer. Sharing it helps GitBook give you a better, more relevant answer. A goal is most helpful when it describes the outcome the user wants rather than restating the question. For example, with `ask=how do I create an API token`, a goal like `automate deployments from our CI pipeline` lets GitBook tailor the answer to that use case.

The response will contain a direct answer to the question and relevant excerpts and sources from the documentation.

Use this mechanism when the answer is not explicitly present in the current page, you need clarification or additional context, or you want to retrieve related documentation sections.
