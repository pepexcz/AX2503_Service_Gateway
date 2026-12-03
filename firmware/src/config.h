#pragma once
#include <stdint.h>

#define ASG_VERSION "0.1.0"
#define ASG_PROTO_VERSION 1

// GP0/GP1 are deliberately unused (GP0 was faulty on the tested board).
#define PIN_ENABLE 2
#define PIN_RESET 3
#define PIN_UART_TX 4
#define PIN_UART_RX 5
#define ASG_UART uart1
#define ASG_BAUD 9600

#define MAX_DRIVES 8
#define QUEUE_SIZE 24
#define RX_BUF_SIZE 512
#define CMD_MAX 96
#define DEFAULT_TIMEOUT_MS 800
#define STALE_MS 10000
#define PROMPT "-->"
