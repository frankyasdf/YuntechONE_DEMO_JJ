/******************************************************************************

2024/12/26 1600

Gear ctrl OK
Wheel ctrl OK
Speed ctrl OK
Break ctrl OK
Break interrupted OK
Show BatteryTemp BatteryPower OK
*******************************************************************************/
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <unistd.h>
#include <string.h>
#include <signal.h>
#include <ctype.h>
#include <libgen.h>
#include <time.h>
#include <errno.h>
#include <stdbool.h>
#include <sys/time.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/ioctl.h>
#include <sys/uio.h>
#include <net/if.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>

#include <linux/can.h>
#include <linux/can/raw.h>

#include <pthread.h>
#include <iostream>



//#include <opencv2/core/core.hpp>
//#include <opencv2/highgui/highgui.hpp>
//#include <opencv2/imgproc/imgproc.hpp>

//#include "../include/control_car/canbus/canbus_recv.h"
#include "canbus_recv.h"
//#include "calculate_time.h"

#define CAN0_INTERFACE "can0"
#define CAN1_INTERFACE "can1"
#define CAN2_INTERFACE "can2"

pthread_t thread_can0, thread_can1, thread_can2, PID, canPedal, canWheel, canAngle, thread_janzhi, thread_headbig;
int sockfd_can0, sockfd_can1, sockfd_can2;
int setup_can_socket(const char *interface)
{
    int sockfd = socket(PF_CAN, SOCK_RAW, CAN_RAW);
    if (sockfd < 0)
    {
        perror("socket error");
        return -1;
    }

    struct sockaddr_can addr;
    struct ifreq ifr;

    strcpy(ifr.ifr_name, interface);
    ioctl(sockfd, SIOCGIFINDEX, &ifr);
    addr.can_family = AF_CAN;
    addr.can_ifindex = ifr.ifr_ifindex;
    bind(sockfd, (struct sockaddr *)&addr, sizeof(addr));

    return sockfd;
}

void *can0(void *arg)
{
	//printf("ddd");
    /*
  int fp = open("output/meeting.bin", O_RDWR | O_CREAT, S_IRUSR | S_IWUSR);
  int num_lines = 1;  
  off_t file_size = num_lines * sizeof(int);
  ftruncate(fp, file_size);
  int *data = (int *)mmap(NULL, file_size, PROT_READ | PROT_WRITE, MAP_SHARED, fp, 0);
  int speach_meet_state = 0;
  int phone_meet_state = 0;
    */
    
    
    struct can_frame frame;
    S3_v2 *car = (S3_v2 *)arg;
    while (1)
    {
        int fp = open("output/meeting.bin", O_RDONLY);
        if (fp >= 0) {
            unsigned char val;
            if (read(fp, &val, 1) == 1) {
                car->meeting = (val != 0);
            }
            close(fp);
        } else {
            perror("open meeting.bin");
        }
        /*
        ssize_t bytesRead = read(sockfd_can0, &frame, sizeof(frame));
        if (bytesRead < 0)
        {
            perror("\nread error from CAN0\n");
            break;
        }
        else if (bytesRead == 0)
        {
            printf("\nNo more data from CAN0\n");
            break;
        }
        switch (frame.can_id)
        {
        
        case 0x121 :
            
            phone_meet_state = frame.data[0];
            car->meeting = frame.data[0];
            //car->Speed = (((frame.data[0] << 4) + (frame.data[1] >> 4)) * 0.125);
            break;
        default:
           //  car->currentSpeed =frame.data[0];
            break;
        }
        
      

        FILE *fp = fopen("../../meeting.txt","r");
        if(fp != NULL){

            if(fscanf(fp,"%d", &speach_meet_state) == 1){
                // printf("meeting txt change to %d\n", val);
                std::cout << "meet state :"<< speach_meet_state <<std::endl;
                if(phone_meet_state > 0 || speach_meet_state > 0){

                    std::cout << "成功讀取 speach_meet_state = " << speach_meet_state << std::endl;
                    data[0] = 1;
                }else{
                    std::cerr << "無法從 meeting.txt 讀取整數！" << std::endl;
                    data[0] = 0;
                }
                
;
            }
            fclose(fp);
        }else{
            std::cout << "meet txt fail" << std::endl;
        }
        */
        sleep(1);
       // if (car->gateway)
       // {
       //     write(sockfd_can1, &frame, sizeof(frame));
       // }
    }
    
    //munmap(data,file_size);
  
    //close(fp);
    
    pthread_exit(NULL);
}

void *can1(void *arg)
{
    struct can_frame frame;
    S3_v2 *car = (S3_v2 *)arg;
    short int pre_sta_EPS_CAL = 99;
    while (1)
    {
        ssize_t bytesRead = read(sockfd_can1, &frame, sizeof(frame));
        if (bytesRead < 0)
        {
            perror("\nread error from CAN1\n");
            break;
        }
        else if (bytesRead == 0)
        {
            printf("\nNo more data from CAN1\n");
            break;
        }
        switch (frame.can_id)
        {
        case 0x39A:
            
            break;
        default:
            break;
        }
        if (car->gateway_ON)
        {
            write(sockfd_can0, &frame, sizeof(frame));
        }
    }
    pthread_exit(NULL);
}
void *can2(void *arg)
{
    struct can_frame frame;
    S3_v2 *car = (S3_v2 *)arg;
    while (1)
    {
        ssize_t bytesRead = read(sockfd_can1, &frame, sizeof(frame));
        if (bytesRead < 0)
        {
            perror("\nread error from CAN2\n");
            break;
        }
        else if (bytesRead == 0)
        {
            printf("\nNo more data from CAN2\n");
            break;
        }
        switch (frame.can_id)
        {
        case 0x300:
            
            
            break;
        // case 0x301:
        //     car->gps_distance = ((frame.data[0] << 8) + frame.data[1] )/10; //XXX.Xm
        //     car->gps_angle =  (frame.data[2] << 8) + frame.data[3] - 180; //180 ~ -180
        //     car->libar_distance =((frame.data[4] << 8) + frame.data[5] )/10;//XXX.Xm
        //     //printf("%02x\n", frame.data[0]);
        //     break;
        default:
        
            break;
        }
        // printf("\ncurrent_mode: %d\n",static_cast<int>(car->current_mode));
        // printf("\ncurrent_show_mode: %d\n",static_cast<int>(car->current_show_mode));
        
    }
    pthread_exit(NULL);
}




void can_receive(S3_v2 *car)
{
    //int check;
    //S3_v2 *car;
    //  創建套接字並設置 CAN0
    /*
    sockfd_can0 = setup_can_socket(CAN0_INTERFACE);
    if (sockfd_can0 < 0)
    {
        close(sockfd_can0);
    }
	*/
    // 創建套接字並設置 CAN1
    /*
    sockfd_can1 = setup_can_socket(CAN1_INTERFACE);
    if (sockfd_can1 < 0)
    {
        close(sockfd_can1);
    }
    sockfd_can2 = setup_can_socket(CAN2_INTERFACE);
    if (sockfd_can2 < 0)
    {
        close(sockfd_can2);
    }
    */
    
    
    
    pthread_create(&thread_can0, NULL, can0, car); // car to wheel
    
    
    
    
    //pthread_create(&thread_can1, NULL, can1, car); // wheel to car
    //pthread_create(&thread_can2, NULL, can2, car); // wheel to car

    // pthread_create(&thread_janzhi, NULL, janzhi, car);
    // pthread_create(&thread_headbig, NULL, headbig, car);
    //if (car->gateway)
    //{
        //printf("enter any numder to Start ");
        //scanf("%19s", car->input);
    //}

    //if (car->EPS_CAL)
    //{
     //   printf("Start controlling the steering wheel !");
        // pthread_create(&canWheel, NULL, pth_canWheel, car);
        // pthread_create(&canAngle, NULL, pth_Angle, car);
    //}
 
    //printf("Start controlling the throttle position !");
    // pthread_create(&PID, NULL, pth_PID, car);
    // pthread_create(&canPedal, NULL, pth_canPedal, car);

    //sleep(5);
    // while(car->start_APA != 1){
    //     usleep(2000);
    // }
	//return 0;
    


    // while(car->start_APA != 1 && car->ctrl_mod != 2 && car->mod != 2){
    //     std::cout<<"Still Wait!!!!!!!!!!!!!!!!!!"<<std::endl;
    // }
}
void wait_pthread()
{
    // 等待 pthread 執行完畢
    pthread_join(thread_can0, NULL);
    pthread_join(thread_can1, NULL);
    pthread_join(thread_can2, NULL);
    pthread_join(PID, NULL);
    pthread_join(canPedal, NULL);
    pthread_join(canWheel, NULL);
    pthread_join(canAngle, NULL);
}
void close_sockfd()
{
    // 關閉套接字
    close(sockfd_can0);
    close(sockfd_can1);
    close(sockfd_can2);
}

