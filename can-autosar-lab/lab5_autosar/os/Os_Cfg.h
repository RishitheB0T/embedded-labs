/*
 * Os_Cfg.h - which tasks exist, how often they run, and what runs inside them.
 * In a real project the RTE generator and the BSW scheduler (SchM) produce this.
 */
#ifndef OS_CFG_H
#define OS_CFG_H

#include "Os.h"

void Task_10ms(void);
void Task_1000ms(void);

#define OS_NUM_TASKS 2u
extern Os_TaskType Os_Tasks[OS_NUM_TASKS];

#endif
