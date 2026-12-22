#ifndef CANBUS_RECV_H
#define CANBUS_RECV_H

#include <vector>
#include <net/if.h>
#include <linux/can.h>
#include <linux/can/raw.h>



typedef struct S3_v2
{
    // VCU
    double BatteryTemp;
    double BatteryPower;

    double Speed;
    double Angle;

    bool gateway_ON;
    bool meeting;

} S3_v2;
extern void can_receive(S3_v2 *car);


#endif
