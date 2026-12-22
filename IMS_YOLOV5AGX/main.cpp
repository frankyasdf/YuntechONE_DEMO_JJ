#include "benchmark.h"
#include "cpu.h"
#include "datareader.h"
#include "layer.h"
#include "net.h"
#include "gpu.h"

#include "cuda_utils.h"
#include "logging.h"
#include "utils.h"
#include "preprocess.h"
#include "postprocess.h"
#include "model.h"
#include "canbus_recv.h"

#if defined(USE_NCNN_SIMPLEOCV)
#include "simpleocv.h"
#else
#include <opencv2/core/core.hpp>
#include <opencv2/highgui/highgui_c.h>
#include <opencv2/imgproc/imgproc.hpp>
#endif
#include <iostream>
#include <chrono>
#include <cmath>

#include <sys/types.h>
#include <sys/stat.h>
#include <fcntl.h>

#include <stdio.h>
#include <vector>
#include <algorithm>
#include <float.h>

#include <alsa/asoundlib.h>
#include <pthread.h>

#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>

//#include <windows.h>
#include <unistd.h>
#include <cstdio>

#include "UltraFace.hpp"
#include "mobilefacenet.h"


//using namespace std;
//using namespace cv;

#define PCM_DEVICE "default"

#define iconsize 200


char name_text[3][256];
char name_path[256];



double start_t;
double start_t2;
double start_t2_n;
double start_t_recong;
double start_ear_d;
double start_ear_p;
cv::Mat icon_head0;
cv::Mat icon_head1;
cv::Mat icon_smoke0;
cv::Mat icon_smoke1;
cv::Mat icon_phone0;
cv::Mat icon_phone1;
cv::Mat icon_sleep0;
cv::Mat icon_sleep1;
cv::Mat head_0;
cv::Mat head_1;
cv::Mat head_2;
cv::Mat head_3;
cv::Mat background;
cv::Mat head;
cv::Mat sleep1;
cv::Mat sleep2;
cv::Mat phone;
cv::Mat smoke;
cv::Mat icon_roi;
cv::Mat result_recong;
cv::Mat result;
//char smoke_c = 0;
//char smoke_nc = 0;
//char phone_c = 0;
//char phone_nc = 0;
//char smoke_c2 = 0;
//char smoke_nc2 = 0;
static char smoke_c = 0;
static char smoke_nc = 0;
static char phone_c = 0;
static char phone_nc = 0;
static char phone_c2 = 0;
static char phone_nc2 = 0;
static char smoke_c2 = 0;
static char smoke_nc2 = 0;
short ear_n_d=0;
short ear_n_p=0;

static bool eye_flag = true;
static bool eye_flag2 = true;
static bool eye_flag2_n = false;
static bool flag_sleep = false;
static bool head_f = true;
static bool heads_f = false;
static bool heads_f2 = false;
static bool smoke_f = false;
static bool phone_f = false;
static bool smoke_f2 = false;
static bool phone_f2 = false;
static bool sleep_f = true;
static bool sleep2_f = true;
static bool sound_f = true;
static bool light_f = true;
static bool temperature_f = true;
static bool flagClose1 = true;
static bool flagClose2 = true;
static bool flagdraw = false;
static bool soundswitch = true;
static bool calibration_d = false;
static bool calibration_p = false;
static bool turn_ear_d = true;
static bool turn_ear_p = true;
char sound_select=4;
//bool faceflag = true;
bool fflag=true;

///////////////////////////


double start_t3;

cv::Mat icon_smoke0_c;
cv::Mat icon_smoke1_c;


cv::Mat icon_roi_c;

char smoke_c_c = 0;
char smoke_nc_c = 0;

int people = 0;

///////////////////////////////

bool flag55=true ,flag5 = false;

double totalFrame =0;
double totalClose =0;
double perclos =0;
double ear_avg_d = 0;
double ear_avg_p = 0;
double ear_result_d  = -1.f;
double ear_result_p  = -1.f;
std::vector<cv::Point3d> model_points;

using namespace nvinfer1;


bool isRotationMatrix(cv::Mat &R)
{
    cv::Mat Rt;
    transpose(R, Rt);
    cv::Mat shouldBeIdentity = Rt * R;
    cv::Mat I = cv::Mat::eye(3,3, shouldBeIdentity.type());
 
    return  norm(I, shouldBeIdentity) < 1e-6;
 
}
cv::Vec3f rotationMatrixToEulerAngles(cv::Mat &R)
{
 
    assert(isRotationMatrix(R));
 
    float sy = sqrt(R.at<double>(0,0) * R.at<double>(0,0) +  R.at<double>(1,0) * R.at<double>(1,0) );
 
    bool singular = sy < 1e-6; // If
 
    float x, y, z;
    if (!singular)
    {
        x = atan2(R.at<double>(2,1) , R.at<double>(2,2));
        y = atan2(-R.at<double>(2,0), sy);
        z = atan2(R.at<double>(1,0), R.at<double>(0,0));
    }
    else
    {
        x = atan2(-R.at<double>(1,2), R.at<double>(1,1));
        y = atan2(-R.at<double>(2,0), sy);
        z = 0;
    }
    return cv::Vec3f(x, y, z);
 
}

void plot_pose_cube(cv::Mat& img, float yaw, float pitch, float roll, float tdx, float tdy, float size){
    float p = pitch * CV_PI / 180;
    float y = -(yaw * CV_PI / 180);
    float r = roll * CV_PI / 180;
    int face_x = tdx - 0.50 * size;
    int face_y = tdy - 0.50 * size;

    int x1 = size * (cos(y) * cos(r)) + face_x;
    int y1 = size * (cos(p) * sin(r) + cos(r) * sin(p) * sin(y)) + face_y;
    int x2 = size * (-cos(y) * sin(r)) + face_x;
    int y2 = size * (cos(p) * cos(r) - sin(p) * sin(y) * sin(r)) + face_y;
    int x3 = size * (sin(y)) + face_x;
    int y3 = size * (-cos(y) * sin(p)) + face_y;

    //Draw base in red
    cv::line(img, cv::Point(int(face_x), int(face_y)), cv::Point(int(x1), int(y1)), cv::Scalar(0, 0, 255), 3);
    cv::line(img, cv::Point(int(face_x), int(face_y)), cv::Point(int(x2), int(y2)), cv::Scalar(0, 0, 255), 3);
    cv::line(img, cv::Point(int(x2), int(y2)), cv::Point(int(x2 + x1 - face_x), int(y2 + y1 - face_y)), cv::Scalar(0, 0, 255), 3);
    cv::line(img, cv::Point(int(x1), int(y1)), cv::Point(int(x1 + x2 - face_x), int(y1 + y2 - face_y)), cv::Scalar(0, 0, 255), 3);
    //Draw pillars in blue
    cv::line(img, cv::Point(int(face_x), int(face_y)), cv::Point(int(x3), int(y3)), cv::Scalar(255, 0, 0), 2);
    cv::line(img, cv::Point(int(x1), int(y1)), cv::Point(int(x1 + x3 - face_x), int(y1 + y3 - face_y)), cv::Scalar(255, 0, 0), 2);
    cv::line(img, cv::Point(int(x2), int(y2)), cv::Point(int(x2 + x3 - face_x), int(y2 + y3 - face_y)), cv::Scalar(255, 0, 0), 2);
    cv::line(img, cv::Point(int(x2 + x1 - face_x), int(y2 + y1 - face_y)),
                 cv::Point(int(x3 + x1 + x2 - 2 * face_x), int(y3 + y2 + y1 - 2 * face_y)), cv::Scalar(255, 0, 0), 2);
    //Draw top in green
    cv::line(img, cv::Point(int(x3 + x1 - face_x), int(y3 + y1 - face_y)),
                 cv::Point(int(x3 + x1 + x2 - 2 * face_x), int(y3 + y2 + y1 - 2 * face_y)), cv::Scalar(0, 255, 0), 2);
    cv::line(img, cv::Point(int(x2 + x3 - face_x), int(y2 + y3 - face_y)),
                 cv::Point(int(x3 + x1 + x2 - 2 * face_x), int(y3 + y2 + y1 - 2 * face_y)), cv::Scalar(0, 255, 0), 2);
    cv::line(img, cv::Point(int(x3), int(y3)), cv::Point(int(x3 + x1 - face_x), int(y3 + y1 - face_y)), cv::Scalar(0, 255, 0), 2);
    cv::line(img, cv::Point(int(x3), int(y3)), cv::Point(int(x3 + x2 - face_x), int(y3 + y2 - face_y)), cv::Scalar(0, 255, 0), 2);

}

struct args{
	char path[256];
	int sec;

};



void *file_thread_1(void* arg){
 
  fflag=false;
  int fp = open("output/phone_smoke.bin", O_RDWR | O_CREAT, S_IRUSR | S_IWUSR);
  int num_lines = 6;  // For example, write 3 integers (0, 2, 4)
  off_t file_size = num_lines * sizeof(int);
  ftruncate(fp, file_size);
  int *data = (int *)mmap(NULL, file_size, PROT_READ | PROT_WRITE, MAP_SHARED, fp, 0);
  
  
	  data[0]=(int)heads_f;
	  data[1]=(int)smoke_f;
	  data[2]=(int)phone_f;
	  data[3]=(int)heads_f2;
	  data[4]=(int)smoke_f2;
	  data[5]=(int)phone_f2;
	  
	    
	  // Sync the memory-mapped data to the file (optional but recommended)
	  msync(data, file_size, MS_SYNC);
  
  
  munmap(data,file_size);
  
  close(fp);
  fflag=true;
}
void *file_thread_2(void* arg){

  int fp = open("output/people.bin", O_RDWR | O_CREAT, S_IRUSR | S_IWUSR);
  off_t file_size = 4;
  ftruncate(fp, file_size);
  int *data = (int *)mmap(NULL, file_size, PROT_READ | PROT_WRITE, MAP_SHARED, fp, 0);
  //snprintf(data, file_size,"%d",people);
  *data = people;
 
  munmap(data,file_size);
  
  close(fp);
  
}


void *play_thread(void* arg)
{
	soundswitch = false;
  struct args* arggg = (struct args*)arg;
	unsigned int pcm, tmp, dir;
	unsigned int rate, channels, seconds;
	snd_pcm_t *pcm_handle;
	snd_pcm_hw_params_t *params;
	snd_pcm_uframes_t frames;
	char *buff;
	int buff_size, loops;
	//while(1){
  
  
	int file = open(arggg->path,O_RDONLY);
	

	rate 	 = 16000;
	channels = 1;
	seconds  = 1;

	/* Open the PCM device in playback mode */
	if (pcm = snd_pcm_open(&pcm_handle, PCM_DEVICE,
					SND_PCM_STREAM_PLAYBACK, 0) < 0) 
		printf("ERROR: Can't open \"%s\" PCM device. %s\n",
					PCM_DEVICE, snd_strerror(pcm));

	/* Allocate parameters object and fill it with default values*/
	snd_pcm_hw_params_alloca(&params);

	snd_pcm_hw_params_any(pcm_handle, params);

	/* Set parameters */
	if (pcm = snd_pcm_hw_params_set_access(pcm_handle, params,
					SND_PCM_ACCESS_RW_INTERLEAVED) < 0) 
		printf("ERROR: Can't set interleaved mode. %s\n", snd_strerror(pcm));

	if (pcm = snd_pcm_hw_params_set_format(pcm_handle, params,
						SND_PCM_FORMAT_S16_LE) < 0) 
		printf("ERROR: Can't set format. %s\n", snd_strerror(pcm));

	if (pcm = snd_pcm_hw_params_set_channels(pcm_handle, params, channels) < 0) 
		printf("ERROR: Can't set channels number. %s\n", snd_strerror(pcm));

	if (pcm = snd_pcm_hw_params_set_rate_near(pcm_handle, params, &rate, 0) < 0) 
		printf("ERROR: Can't set rate. %s\n", snd_strerror(pcm));

	/* Write parameters */
	if (pcm = snd_pcm_hw_params(pcm_handle, params) < 0)
		printf("ERROR: Can't set harware parameters. %s\n", snd_strerror(pcm));

	/* Resume information */
	//printf("PCM name: '%s'\n", snd_pcm_name(pcm_handle));

	//printf("PCM state: %s\n", snd_pcm_state_name(snd_pcm_state(pcm_handle)));

	snd_pcm_hw_params_get_channels(params, &tmp);
	//printf("channels: %i ", tmp);

//	if (tmp == 1)
//		printf("(mono)\n");
//	else if (tmp == 2)
//		printf("(stereo)\n");

	snd_pcm_hw_params_get_rate(params, &tmp, 0);
	//printf("rate: %d bps\n", tmp);

	//printf("seconds: %d\n", seconds);	

	/* Allocate buffer to hold single period */
	snd_pcm_hw_params_get_period_size(params, &frames, 0);

	buff_size = frames * channels * 2 /* 2 -> sample size */;
	buff = (char *) malloc(buff_size);

	snd_pcm_hw_params_get_period_time(params, &tmp, NULL);
	
	for (loops = (seconds * arggg->sec) / tmp; loops > 0; loops--) {

		if (pcm = read(file, buff, buff_size) == 0) {
			//printf("Early end of file.\n");
      sound_select=4;
      soundswitch = true;
			return 0;
		}
		
		if (pcm = snd_pcm_writei(pcm_handle, buff, frames) == -EPIPE) {
			printf("XRUN.\n");
			snd_pcm_prepare(pcm_handle);
		} else if (pcm < 0) {
			printf("ERROR. Can't write to PCM device. %s\n", snd_strerror(pcm));
		}
	}

	snd_pcm_drain(pcm_handle);
	snd_pcm_close(pcm_handle);
	free(buff);
  sound_select=4;
  soundswitch = true;
	//}
}







static Logger gLogger;
const static int kOutputSize = kMaxNumOutputBbox * sizeof(Detection) / sizeof(float) + 1;

bool parse_args(int argc, char** argv, std::string& wts, std::string& engine, bool& is_p6, float& gd, float& gw, std::string& img_dir) {
  //if (argc < 4) return false;
  if (std::string(argv[1]) == "-s" && (argc == 5 || argc == 7)) {
    wts = std::string(argv[2]);
    engine = std::string(argv[3]);
    auto net = std::string(argv[4]);
    if (net[0] == 'n') {
      gd = 0.33;
      gw = 0.25;
    } else if (net[0] == 's') {
      gd = 0.33;
      gw = 0.50;
    } else if (net[0] == 'm') {
      gd = 0.67;
      gw = 0.75;
    } else if (net[0] == 'l') {
      gd = 1.0;
      gw = 1.0;
    } else if (net[0] == 'x') {
      gd = 1.33;
      gw = 1.25;
    } else if (net[0] == 'c' && argc == 7) {
      gd = atof(argv[5]);
      gw = atof(argv[6]);
    } else {
      return false;
    }
    if (net.size() == 2 && net[1] == '6') {
      is_p6 = true;
    }
  } else if (std::string(argv[1]) == "-d" ) {
    engine = std::string(argv[2]);
    img_dir = std::string(argv[3]);
  } else {
    return false;
  }
  return true;
}

void prepare_buffers(ICudaEngine* engine, float** gpu_input_buffer, float** gpu_output_buffer, float** cpu_output_buffer) {
  assert(engine->getNbBindings() == 2);
  // In order to bind the buffers, we need to know the names of the input and output tensors.
  // Note that indices are guaranteed to be less than IEngine::getNbBindings()
  const int inputIndex = engine->getBindingIndex(kInputTensorName);
  const int outputIndex = engine->getBindingIndex(kOutputTensorName);
  assert(inputIndex == 0);
  assert(outputIndex == 1);
  // Create GPU buffers on device
  CUDA_CHECK(cudaMalloc((void**)gpu_input_buffer, kBatchSize * 3 * kInputH * kInputW * sizeof(float)));
  CUDA_CHECK(cudaMalloc((void**)gpu_output_buffer, kBatchSize * kOutputSize * sizeof(float)));

  *cpu_output_buffer = new float[kBatchSize * kOutputSize];
}

void infer(IExecutionContext& context, cudaStream_t& stream, void** gpu_buffers, float* output, int batchsize) {
  context.enqueue(batchsize, gpu_buffers, stream, nullptr);
  CUDA_CHECK(cudaMemcpyAsync(output, gpu_buffers[1], batchsize * kOutputSize * sizeof(float), cudaMemcpyDeviceToHost, stream));
  cudaStreamSynchronize(stream);
}

void serialize_engine(unsigned int max_batchsize, bool& is_p6, float& gd, float& gw, std::string& wts_name, std::string& engine_name) {
  // Create builder
  IBuilder* builder = createInferBuilder(gLogger);
  IBuilderConfig* config = builder->createBuilderConfig();

  // Create model to populate the network, then set the outputs and create an engine
  ICudaEngine *engine = nullptr;
  if (is_p6) {
    engine = build_det_p6_engine(max_batchsize, builder, config, DataType::kFLOAT, gd, gw, wts_name);
  } else {
    engine = build_det_engine(max_batchsize, builder, config, DataType::kFLOAT, gd, gw, wts_name);
  }
  assert(engine != nullptr);

  // Serialize the engine
  IHostMemory* serialized_engine = engine->serialize();
  assert(serialized_engine != nullptr);

  // Save engine to file
  std::ofstream p(engine_name, std::ios::binary);
  if (!p) {
    std::cerr << "Could not open plan output file" << std::endl;
    assert(false);
  }
  p.write(reinterpret_cast<const char*>(serialized_engine->data()), serialized_engine->size());

  // Close everything down
  engine->destroy();
  config->destroy();
  serialized_engine->destroy();
  builder->destroy();
}

void deserialize_engine(std::string& engine_name, IRuntime** runtime, ICudaEngine** engine, IExecutionContext** context) {
  std::ifstream file(engine_name, std::ios::binary);
  if (!file.good()) {
    std::cerr << "read " << engine_name << " error!" << std::endl;
    assert(false);
  }
  size_t size = 0;
  file.seekg(0, file.end);
  size = file.tellg();
  file.seekg(0, file.beg);
  char* serialized_engine = new char[size];
  assert(serialized_engine);
  file.read(serialized_engine, size);
  file.close();

  *runtime = createInferRuntime(gLogger);
  assert(*runtime);
  *engine = (*runtime)->deserializeCudaEngine(serialized_engine, size);
  assert(*engine);
  *context = (*engine)->createExecutionContext();
  assert(*context);
  delete[] serialized_engine;
}




float eye_ear(int eye_top1 , int eye_top2, int eye_bottom1, int eye_bottom2, int eye_left, int eye_right){
	
	float A = abs(eye_top1 - eye_bottom1);
	float B = abs(eye_top2 - eye_bottom2);
	float C = 2.0 * abs(eye_left - eye_right);
	float ear = (A+B)/C;
	return ear;

}

//要對點
float ear(float *out,int landmark_size_width, int landmark_size_height, int x1, int y1) {
	
	float eye_left = eye_ear(out[123]*landmark_size_height+y1, out[127]*landmark_size_height+y1,
							 out[135]*landmark_size_height+y1, out[131]*landmark_size_height+y1,
							 out[120]*landmark_size_width+x1, out[128]*landmark_size_width+x1);

    float eye_right = eye_ear(out[139]*landmark_size_height+y1, out[143]*landmark_size_height+y1,
							  out[151]*landmark_size_height+y1, out[147]*landmark_size_height+y1,
							  out[136]*landmark_size_width+x1, out[144]*landmark_size_width+x1);

	float ear = (eye_left+eye_right)/2.f;

	return ear;
}

void sleepimg(){

	
	  sleep2_f = false;
    sound_f = false;
    light_f = false;
    temperature_f = false;
  
	//為了只跑一次
	if(flag55 ){

			//py("./python/led_o.py");
			flag55 =false;
			flag5 = true;

		}
	
	


}


static int landmark_detector(ncnn::Net &pfld, cv::Mat &bgr, float * landmarks,  int img_size = 112)
{
    ncnn::Mat out;
 
    pfld.opt.use_bf16_storage = true;
    //pfld.opt.use_vulkan_compute = true;
    ncnn::Mat in = ncnn::Mat::from_pixels_resize(bgr.data, ncnn::Mat::PIXEL_BGR, bgr.cols, bgr.rows, img_size, img_size);
    const float norm_vals[3] = {1 / 255.f, 1 / 255.f, 1 / 255.f};
    in.substract_mean_normalize(0, norm_vals);
    time_t begin_t  = clock();
    
    ncnn::Extractor ex = pfld.create_extractor();
    //ex.set_num_threads(8);
    ex.input("input", in);
    ex.extract("output", out);
    
    time_t end_t  = clock();
    double time = (double)(end_t - begin_t) / CLOCKS_PER_SEC / 1;
    //std::cout << "timeff = " << time * 1000  << "ms" << std::endl;
    //std::cout << "FPS: " << 1 / time  << std::endl;
    for (int j = 0; j < out.w; j++)
    {
        landmarks[j] = out[j];
//        std::cout << j <<" " << landmarks[j] << std::endl;
    }
    return 0;
}

void passengerFaceBehavior(float ear)
{
	if(ear < ear_result_p){
		
		if(eye_flag2) 
		{
			start_t2 = ncnn::get_current_time();
			eye_flag2=false;
			
		}
	//	printf("ear_time=%f\n",(double)(ncnn::get_current_time() - start_t2)/1000.f);
			
		if((double)(ncnn::get_current_time() - start_t2)/1000.f > 2.0f){
			sleepimg();
			eye_flag2_n=true;
        
		}
		if(flag5){
			sleepimg();
		}
    }
	else
	{
		eye_flag2=true;
		if(eye_flag2_n) 
		{
		start_t2_n = ncnn::get_current_time();
		eye_flag2_n=false;
		
		}
		//printf("%d\n",(ncnn::get_current_time() - start_t2_n)/1000.f);
		if((double)(ncnn::get_current_time() - start_t2_n)/1000.f > 2.0f){
			//為了只跑一次
			if(flag5 ){     //reset

	
				//py("./python/led_x.py");
				
				flag5 =false;
				flag55 = true;
				flag_sleep = true;
				
			}
			
		}
		if(flag5){
			sleepimg();
		}
			
	}		
}


void driveFaceBehavior(float ear ,char turn)
{

	//printf("totalFrame = %f\n",totalFrame);
        //printf("totalClose = %f\n",totalClose);
    //flagdraw = true;


    if(eye_flag) 
	{
		start_t = ncnn::get_current_time();
		eye_flag=false;
	}
    totalFrame++;
    if(ear < ear_result_d )
    {
        totalClose ++;
    }

    if((double)(ncnn::get_current_time() - start_t)/1000.f> 2.0f)
    {
        eye_flag=true;
        perclos =totalClose/totalFrame;

        //printf("totalFrame = %f\n",totalFrame);
        //printf("totalClose = %f\n",totalClose);
        //printf("perclos = %f\n",totalClose/totalFrame);

        totalClose = 0;
        totalFrame = 0;

	}

    if((perclos) > 0.7f)
    {
        sleep_f = false;
        sound_select=1;
		//flagdraw = false;

    }
    if(turn){
		  head_f = false;
      sound_select=0;
	//	eye_flag=true;
       // flagdraw = false;
	//	sleep_f = true;
   //     totalClose = 0;
    //    totalFrame = 0;
	}
    //printf("turn = %d\n",turn);
	/*

	if(turn == 1){
		head_f = false;
		eye_flag=true;
	}
	else{

		if(ear < 0.095f  ){
			
			if(eye_flag) 
			{
				start_t = ncnn::get_current_time();
				eye_flag=false;
			}
		 //   printf("ear_time=%f\n",(double)(ncnn::get_current_time() - start_t)/1000.f);
        
			if((double)(ncnn::get_current_time() - start_t)/1000.f> 2.0f){
			
            	sleep_f = false;
			}
        }
		else
		{
			eye_flag=true;
		}
	}
			
	*/
}

void draw_bbox(std::vector<cv::Mat>& img_batch, std::vector<std::vector<Detection>>& res_batch) {
  for (size_t i = 0; i < img_batch.size(); i++) {
    //float temp = 0;
    //float smoke_prob=0;
//    float phone_prob=0;
//    float *smoke_rect;
//    float *phone_rect;
   // bool* pho = &phone_f;
    int middle;
    
    auto& res = res_batch[i];
    cv::Mat img = img_batch[i];
    //printf("%lf\n",res[1].bbox[0]);
    
    //劃上所有的bbox
    for (size_t j = 0; j < res.size(); j++) {
      //if(res[j].bbox[0] > 159){
           // fprintf(stderr, "%d = %.5f at %.2f %.2f %.2f x %.2f\n", obj.label, obj.prob,
            //    obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height);
	cv::Rect r = get_rect(img, res[j].bbox);
	middle = r.x + r.width/2;
	//std::cout << middle << std::endl;
            //cv::rectangle(bgr, obj.rect, cv::Scalar(255, 0, 0));
	if(middle>740){
            switch ((int)res[j].class_id)
            {
                case 0:
                   if(res[j].conf>0.70)
                   {
                   	heads_f = true;
                   }
                    //cv::rectangle(bgr, obj.rect, cv::Scalar(255, 0, 255),2);
                break;
                case 1:
                {
                  if(res[j].conf>0.7)
                  {
                  
                  smoke_c++;
                  
                  if(smoke_c > 8)
                    {
                    //cv::Rect r = get_rect(img, res[j].bbox);
                    cv::rectangle(img, r, cv::Scalar(255, 0, 255), 2);
                    smoke_f=true;
                    sound_select=3;
                    //image(cv::Rect(0, 0, image.cols/2, image.rows)) = image2;
                    smoke_nc = 0;
                    smoke_c = 10;
                  }
                  }
                  else
                  {
                    smoke_nc++;
                    if(smoke_nc > 8){
                    	smoke_c = 0;
                    	smoke_nc=16;
                    
                    } 
                  }
                
                    
                break;
                }
                case 2:
                
                {
                  if(res[j].conf>0.8)
                  {
                  phone_c++;
                  
                    if(phone_c > 8)
                      {
                      //cv::Rect r = get_rect(img, res[j].bbox);
                      cv::rectangle(img, r, cv::Scalar(255, 255, 0), 2);
                      phone_f= true;
                      sound_select=2;
                      //image(cv::Rect(image.cols/2, 0, image.cols/2, image.rows)) =image2; 
                      phone_nc = 0;
                      phone_c=10;
                      }	
                  }
                  else
                  {
                    phone_nc++;
                    if(phone_nc > 8) {
                    	phone_c = 0;
                    	phone_nc=11;
                    
                    }
                  }
                
                  break;
                }
            }

	}
	else{
	switch ((int)res[j].class_id)
            {
                case 0:
                    if(res[j].conf>0.70)
                   {
                   	heads_f2 = true;
                   }
                    //cv::rectangle(bgr, obj.rect, cv::Scalar(255, 0, 255),2);
                break;
                case 1:
                {
                  if(res[j].conf>0.7)
                  {
                  
                  smoke_c2++;
                  
                  if(smoke_c2 > 8)
                    {
                    //cv::Rect r = get_rect(img, res[j].bbox);
                    cv::rectangle(img, r, cv::Scalar(255, 0, 255), 2);
                    smoke_f2=true;
                    sound_select=3;
                    //image(cv::Rect(0, 0, image.cols/2, image.rows)) = image2;
                    smoke_nc2 = 0;
                    smoke_c2 = 10;
                  }
                  }
                  else
                  {
                    smoke_nc2++;
                    if(smoke_nc2 > 8){
                    	smoke_c2= 0;
                    	smoke_nc2=16;
                    
                    } 
                  }
                
                    
                break;
                }
                case 2:
                
                {
                  if(res[j].conf>0.8)
                  {
                  phone_c2++;
                  
                    if(phone_c2 > 8)
                      {
                      //cv::Rect r = get_rect(img, res[j].bbox);
                      cv::rectangle(img, r, cv::Scalar(255, 255, 0), 2);
                      phone_f2= true;
                      sound_select=2;
                      //image(cv::Rect(image.cols/2, 0, image.cols/2, image.rows)) =image2; 
                      phone_nc2 = 0;
                      phone_c2=10;
                      }	
                  }
                  else
                  {
                    phone_nc2++;
                    if(phone_nc2 > 8) {
                    	phone_c2 = 0;
                    	phone_nc2=11;
                    
                    }
                  }
                
                  break;
                }
            }
	
	
	
	
	}
       // }



      //cv::Rect r = get_rect(img, res[j].bbox);
      //cv::rectangle(img, r, cv::Scalar(0x27, 0xC1, 0x36), 2);
      //cv::putText(img, std::to_string((int)res[j].class_id), cv::Point(r.x, r.y - 1), cv::FONT_HERSHEY_PLAIN, 1.2, cv::Scalar(0xFF, 0xFF, 0xFF), 2);
      
    }
    //std::cout << res.size() << std::endl;
    //std::cout << heads_f<< std::endl;
    //std::cout << heads_f2<< std::endl;
  }
}

bool cmpArea(Detection lsh, Detection rsh) {
    if (lsh.bbox[2] < rsh.bbox[2])
        return false;
    else
        return true;
}

int datection_f(std::vector<cv::Mat>& img_batch, ncnn::Net &pfld, std::vector<std::vector<Detection>>& res_batch){
    pthread_t filew;
    //char objCount = 0;
    bool face_d = false;
    bool face_p = false;
    cv::Mat& frame_f=img_batch[0];
    const int num_landmarks = 106 * 2;
/******************************************
    std::vector<Object> objects_f;
    detect_yolov5(frame_f, objects_f);
    if(flagdraw)
        draw_objects(frame_f, objects_f);
*********************************************/
	std::vector<Detection> objects_face;
    auto& res = res_batch[0];
	for(size_t i = 0; i < res.size(); i++)
    {
		Detection obj = res[i];		
		if(obj.conf> 0.75f && !(obj.class_id))
        {
			objects_face.emplace_back(obj);
			//cout << obj.prob << endl << obj.label<<endl;
		}
	}
	if(objects_face.size()>1)
		sort(objects_face.begin(), objects_face.end(), cmpArea);
  people = objects_face.size();
	//pthread_create(&filew, NULL, file_thread_2,NULL);
	//cout << objects_face.size() << endl;
	
    int det_w = 320;
    int det_h = 180;

    
    for(size_t i = 0; 1 < objects_face.size() ? (i < 2) :( i < objects_face.size()); i++) 
    {
        Detection& obj = objects_face[i];
       // printf("count %d  %f\n",obj.label ,obj.prob);
		//std::cout << obj.bbox[0] << std::endl << obj.class_id<<std::endl;
       //@
       
       if(0 <  obj.bbox[0]- obj.bbox[2]
        && obj.bbox[0] + obj.bbox[2]< 325
        && 50 < obj.bbox[1]- obj.bbox[3]
        && obj.bbox[1] + obj.bbox[3] < 250)
        {
            int x = obj.bbox[0]-obj.bbox[2]/2;
            int y = obj.bbox[1]-obj.bbox[3]/2;
            int w = obj.bbox[2];
            int h = obj.bbox[3];
            int shift = w * 0.01;
            //std::cout << obj.bbox[1]+obj.bbox[3]/2<< std::endl << obj.class_id<<std::endl;
            //int centerx = obj.bbox[0];
            //等比例縮放回去
            x = (x - shift) < 0 ? 0: x - shift;
            y = (y - shift) < 0 ? 0: y - shift;
            w = w + shift * 2;
            h = h + shift * 2;

            x = int(x  * 1.0 / det_w * frame_f.cols);
            y = int(y  * 1.0 / det_h * frame_f.rows);
            w = int(w * 1.0 / det_w * frame_f.cols);
            h = int(h * 1.0 / det_h * frame_f.rows);


            w = (w > frame_f.cols) ? frame_f.cols : w;
            h = (h > frame_f.rows) ? frame_f.rows : h;
            

            //if(x + w >= frame_f.cols) w = frame_f.cols - x;
            //if(y + h >= frame_f.rows) h = frame_f.rows - y+200;
           
            //printf("count\n");
            cv::Rect r = get_rect(frame_f, obj.bbox);
            
            cv::Mat ROI(frame_f, r);
            

            //cv::imshow("demo",ROI);
            cv::resize(ROI, ROI, cv::Size(112, 112));
            
            //cv::imshow("demo",ROI);
            
            float landmarks[num_landmarks];
            landmark_detector(pfld, ROI, landmarks, 112);
            
            
            
            std::vector<cv::Point2d> image_points;
            image_points.push_back( cv::Point2d(landmarks[33 * 2] * w + x, landmarks[33 * 2 + 1] * h + y) );    // LEFT_EYEBROW_LEFT
            image_points.push_back( cv::Point2d(landmarks[38 * 2] * w + x, landmarks[38 * 2 + 1] * h + y) );    // LEFT_EYEBROW_RIGHT
            image_points.push_back( cv::Point2d(landmarks[50 * 2] * w + x, landmarks[50 * 2 + 1] * h + y) );    // RIGHT_EYEBROW_LEFT
            image_points.push_back( cv::Point2d(landmarks[46 * 2] * w + x, landmarks[46 * 2 + 1] * h + y) );    // RIGHT_EYEBROW_RIGHT
            image_points.push_back( cv::Point2d(landmarks[60 * 2] * w + x, landmarks[60 * 2 + 1] * h + y) );    // LEFT_EYE_LEFT
            image_points.push_back( cv::Point2d(landmarks[64 * 2] * w + x, landmarks[64 * 2 + 1] * h + y) );    // LEFT_EYE_RIGHT
            image_points.push_back( cv::Point2d(landmarks[68 * 2] * w + x, landmarks[68 * 2 + 1] * h + y) );    // RIGHT_EYE_LEFT
            image_points.push_back( cv::Point2d(landmarks[72 * 2] * w + x, landmarks[72 * 2 + 1] * h + y) );    // RIGHT_EYE_RIGHT
            image_points.push_back( cv::Point2d(landmarks[55 * 2] * w + x, landmarks[55 * 2 + 1] * h + y) );    // NOSE_LEFT
            image_points.push_back( cv::Point2d(landmarks[59 * 2] * w + x, landmarks[59 * 2 + 1] * h + y) );    // NOSE_RIGHT
            image_points.push_back( cv::Point2d(landmarks[76 * 2] * w + x, landmarks[76 * 2 + 1] * h + y) );    // MOUTH_LEFT
            image_points.push_back( cv::Point2d(landmarks[82 * 2] * w + x, landmarks[82 * 2 + 1] * h + y) );    // MOUTH_RIGHT
            image_points.push_back( cv::Point2d(landmarks[85 * 2] * w + x, landmarks[85 * 2 + 1] * h + y) );    // LOWER_LIP
            image_points.push_back( cv::Point2d(landmarks[16 * 2] * w + x, landmarks[16 * 2 + 1] * h + y) );    // CHIN


            double focal_length = frame_f.cols; // Approximate focal length.
            cv::Point2d center = cv::Point2d((double)frame_f.cols/2,(double)frame_f.cols/2);
            cv::Mat camera_matrix = (cv::Mat_<double>(3,3) << focal_length, 0, center.x, 0 , focal_length, center.y, 0, 0, 1);
            cv::Mat dist_coeffs = cv::Mat::zeros(4,1,cv::DataType<double>::type); // Assuming no lens distortion
            //TRACKED_POINTS = [33, 38, 50, 46, 60, 64, 68, 72, 55, 59, 76, 82, 85, 16]
            
            cv::Mat rotation_vector; // Rotation in axis-angle form
            cv::Mat translation_vector;
            cv::Mat rotation_matrix(3, 3, cv::DataType<double>::type);

            cv::solvePnP(model_points, image_points, camera_matrix, dist_coeffs, rotation_vector, translation_vector);


            cv::Rodrigues(rotation_vector, rotation_matrix);
            cv::Vec3f vec;
            vec=rotationMatrixToEulerAngles(rotation_matrix);

            vec[0]*=180.0/3.141592653589793;
            vec[1]*=180.0/3.141592653589793;
            vec[2]*=180.0/3.141592653589793;
            //plot_pose_cube(frame_f,vec[1],-vec[0],vec[2],landmarks[53 * 2] * w + x,landmarks[53 * 2 + 1] * h + y-420,w);
            //std::cout << "Vector: " << vec << std::endl;
            int turn = 0;  //@
            
            for(int i=0; i < num_landmarks / 2;i++){
                cv::circle(frame_f, cv::Point(landmarks[i * 2] * w + x, landmarks[i * 2 + 1] * h + y-275), 3,cv::Scalar(0, 0, 255), -1);
            }
            float ear_value = ear(landmarks, frame_f.cols, frame_f.rows, x, y);
            
            if(obj.bbox[0] < 160) //@
            {
              face_p = true;  
              cv::putText(frame_f,"Pitch:" + std::to_string(int(-vec[0])),cv::Point(30,frame_f.rows-60),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),1);
            
            	cv::putText(frame_f,"Yaw:" + std::to_string(int(vec[1])),cv::Point(30,frame_f.rows-40),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),1);
            
            	cv::putText(frame_f,"Roll:" + std::to_string(int(vec[2])),cv::Point(30,frame_f.rows-20),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),1);
              printf("ear =  %f\n",ear_value);
              printf("earavg_p =  %f\n",ear_result_p); 


              if(15<vec[0]  || vec[0]<-13 || vec[1]>42 || vec[1]<-60){
                	//turn =1;
                  if(!calibration_p){
                	  turn_ear_p =true;
                    cv::putText(frame_f,"Loading...",cv::Point(200,50),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),2);

                    ear_avg_p=0;
                    ear_n_p=0;
                  }
                } 
                else if(!calibration_p){
                  ear_avg_p+=ear_value;
                  ear_n_p ++;
                  //printf("55555555555555555555555555555555555555555555555555555555555555555555555555");
                  cv::putText(frame_f,"Loading...",cv::Point(200,50),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),2);







                  
                  if(turn_ear_p){
                    //printf("55555555555555555555555555555555555555555555555555555555555555555555555555");
                    start_ear_p = ncnn::get_current_time();
                    turn_ear_p=false;
                  }

                  //10秒成功
                  if((double)(ncnn::get_current_time() - start_ear_p)/1000.f> 10.2f){
                    calibration_p = true;//成功的表示
                    ear_result_p = (ear_avg_p/ear_n_p)*2/3;
                    //printf("ear avg %f\n",ear_avg *2/3);
                    //printf("ear avg %f",ear_avg);
                    
                    return 0;
                  }

                }
              



              passengerFaceBehavior(ear_value);
               // if(17<vec[0]){
                //sleep_f = true;
                //eye_flag2=true;	
                //}
            }
            else
            {
              face_d = true;
              cv::putText(frame_f,"Pitch:" + std::to_string(int(-vec[0])),cv::Point(frame_f.cols-130,frame_f.rows-60),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),1);
            
            	cv::putText(frame_f,"Yaw:" + std::to_string(int(vec[1])),cv::Point(frame_f.cols-130,frame_f.rows-40),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),1);
            
            	cv::putText(frame_f,"Roll:" + std::to_string(int(vec[2])),cv::Point(frame_f.cols-130,frame_f.rows-20),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),1);
              printf("ear =  %f\n",ear_value);
              printf("earavg_d =  %f\n",ear_result_d); 
                
               
                
                if(15<vec[0]  || vec[0]<-13 || vec[1]>42 || vec[1]<-50){
                	turn =1;
                  if(!calibration_d){
                	  turn_ear_d =true;
                    cv::putText(frame_f,"Loading...",cv::Point(frame_f.cols-250,50),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),2);

                    ear_avg_d=0;
                    ear_n_d=0;
                  }
                } 
                else if(!calibration_d){
                  ear_avg_d+=ear_value;
                  ear_n_d ++;
                  //printf("55555555555555555555555555555555555555555555555555555555555555555555555555");
                  cv::putText(frame_f,"Loading...",cv::Point(frame_f.cols-250,50),cv::FONT_HERSHEY_COMPLEX,0.7,cv::Scalar(0,255,255),2);







                  
                  if(turn_ear_d){
                    //printf("55555555555555555555555555555555555555555555555555555555555555555555555555");
                    start_ear_d = ncnn::get_current_time();
                    turn_ear_d=false;
                  }

                  //10秒成功
                  if((double)(ncnn::get_current_time() - start_ear_d)/1000.f> 10.2f){
                    calibration_d = true;//成功的表示
                    ear_result_d = (ear_avg_d/ear_n_d)*2/3;
                    //printf("ear avg %f\n",ear_avg *2/3);
                    //printf("ear avg %f",ear_avg);
                    
                    return 0;
                  }

                }
                
                //printf("%d\n\n",turn);
                
                driveFaceBehavior(ear_value, turn);
               // printf("ear =  %f\n",ear_value);
               
            }
            //if(17<vec[0]){
                //sleep_f = true;
                //eye_flag=true;	
            // }
             
            //runlandmark2(ROI, frame_f,frame_b, landmark, obj.rect.x, obj.rect.y,false);
            //objCount++;
        }
		//printf("%d\n",num_box);    
        //cv::putText(image_1, name_text[name_id], cv::Point(x1, y1-40), cv::FONT_HERSHEY_COMPLEX, 0.6, cv::Scalar(0, 0, 255),2);
        //printf("dis = %f\n",dis);
    }
    if(!face_p){
      calibration_p = false;
      ear_result_p = -1.f;
      turn_ear_p =true;
      ear_avg_p=0;
      ear_n_p=0;


    }
    if(!face_d){
      calibration_d = false;
      ear_result_d = -1.f;
      turn_ear_d =true;
      ear_avg_d=0;
      ear_n_d=0;
    }
    


    return 0;
}





void icon_stick(cv::Mat output){
  for(int ix = 1;ix<iconsize;ix++){
    for(int jx = 1;jx<iconsize;jx++){
      cv::Vec3b &rgb_head = head.at<cv::Vec3b>(ix, jx);
      //cv::Vec3b &rgb_sleep = sleep1.at<cv::Vec3b>(ix, jx);
      cv::Vec3b &rgb_smoke = smoke.at<cv::Vec3b>(ix, jx);
      cv::Vec3b &rgb_phone = phone.at<cv::Vec3b>(ix, jx);
      //cv::Vec3b &rgb_sleep2 = sleep2.at<cv::Vec3b>(ix, jx);
	if (rgb_smoke[1]<230)
        output.at<cv::Vec3b>(ix+60, (iconsize*3)+80+100+jx) = smoke.at<cv::Vec3b>(ix, jx);
  	if (rgb_phone[1] <230)
        output.at<cv::Vec3b>(ix+60, (iconsize*2)+80+50+jx) = phone.at<cv::Vec3b>(ix, jx);
	if (rgb_head[1]<230)
        output.at<cv::Vec3b>(ix+60, (iconsize)+80+jx) = head.at<cv::Vec3b>(ix, jx);
        
        
      /*                 
      if (rgb_head[1]+rgb_head[2] >90 )
        output.at<cv::Vec3b>(ix+10, output.cols-iconsize-15+jx) = head.at<cv::Vec3b>(ix, jx);
      if (rgb_sleep[1]+rgb_sleep[2] >90 )
        output.at<cv::Vec3b>(ix+iconsize+30, output.cols-iconsize-15+jx) = sleep1.at<cv::Vec3b>(ix, jx);
      if (rgb_smoke[1]+rgb_smoke[2] >90 )
        output.at<cv::Vec3b>(ix+iconsize+iconsize+60, output.cols-iconsize-15+jx) = smoke.at<cv::Vec3b>(ix, jx);
      if (rgb_phone[1]+rgb_phone[2]>90 )
        output.at<cv::Vec3b>(ix+iconsize+iconsize+iconsize+90, output.cols-iconsize-15+jx) = phone.at<cv::Vec3b>(ix, jx);
      if (rgb_sleep2[1]+rgb_sleep2[2] >90)
        output.at<cv::Vec3b>(ix+10, jx+15) = sleep2.at<cv::Vec3b>(ix, jx);
      */ 
    }      
  }

}

void camera(cv::Mat output){
  cv::namedWindow("output",CV_WINDOW_NORMAL);
	cv::setWindowProperty("output", CV_WND_PROP_FULLSCREEN, CV_WINDOW_FULLSCREEN);    
  cv::imshow("output", output);
  cv::waitKey(1);

}


















int main(int argc, char** argv) {
  cudaSetDevice(kGpuId);

	struct args d1[4];
	S3_v2 *car =(S3_v2 *)malloc(sizeof(S3_v2));
  std::string wts_name = "";               //wts檔位置
    std::string engine_name = "";           //engine檔位置
    bool is_p6 = false;
    float gd = 0.0f, gw = 0.0f;
    std::string img_dir;
    //cv::VideoCapture cap(argv[3]);
    argv[1]="-d";
    argv[2]="best.engine";
    cv::VideoCapture cap(0,cv::CAP_V4L2);
    int ix,jx;
    bool flagswit = true;
    bool cameraActive = true;


    int swit;
                
    int name_count = 0;
    int name_id = 0;
    char szTest[256] = {0};
    const char * param_path = "./model/ncnncols.param";
    const char * bin_path = "./model/ncnncols.bin";
    const char * param_path2 = "./model/RFB-320.param";
    const char * bin_path2 = "./model/RFB-320.bin";
    
    //bool* pho = &phone_f;
    pthread_t player;
    pthread_t filew;
    
  
  
    FILE *fp = fopen("User-information/name.txt", "r");
    
    
    while(!feof(fp))
    {
        fscanf(fp, "%s\n", szTest);
            //printf("%s\n",szTest);
        strcpy(name_text[name_count],szTest);
        name_count++;
    }
    printf("%s\n",name_text[0]);
    printf("%s\n",name_text[1]);
    printf("%s\n",name_text[2]);
    sprintf(name_path, "User-information/%s", name_text[0]);
    fclose(fp);

    //double start1 = ncnn::get_current_time();


    snprintf(d1[0].path,sizeof(d1[0].path),"/home/es912-23/sound/look.wav");
	  //d1.path ="/home/es912-23/sound/look.wav";
	  d1[0].sec = 1600000;
    
    snprintf(d1[1].path,sizeof(d1[1].path),"/home/es912-23/sound/sleep.wav");
	  //d1.path ="/home/es912-23/sound/look.wav";
	  d1[1].sec = 1600000;

    snprintf(d1[2].path,sizeof(d1[2].path),"/home/es912-23/sound/phone.wav");
	  //d1.path ="/home/es912-23/sound/look.wav";
	  d1[2].sec = 1600000;

    snprintf(d1[3].path,sizeof(d1[3].path),"/home/es912-23/sound/smoke.wav");
	  //d1.path ="/home/es912-23/sound/look.wav";
	  d1[3].sec = 1300000;



    //icon_head0 = cv::imread("icon/head0.jpg");
    //icon_head1 = cv::imread("icon/head1.jpg");
    icon_smoke0 = cv::imread("icon/smoke.png");
    icon_smoke1 = cv::imread("icon/smoke2.png");
    icon_phone0 = cv::imread("icon/phone.png");
    icon_phone1 = cv::imread("icon/phone2.png");
    background  = cv::imread("icon/background.png");
    head_0 = cv::imread("icon/Head-0.png");
    head_1 = cv::imread("icon/Head-1.png");
    head_2 = cv::imread("icon/Head-2.png");
    head_3 = cv::imread("icon/Head-3.png");
    //icon_sleep0 = cv::imread("icon/sleep0.jpg");
    //icon_sleep1 = cv::imread("icon/sleep1.jpg");

    model_points.push_back(cv::Point3d(6.825897, 6.760612, 4.402142));               // LEFT_EYEBROW_LEFT
    model_points.push_back(cv::Point3d(1.330353, 7.122144, 6.903745));          // LEFT_EYEBROW_RIGHT
    model_points.push_back(cv::Point3d(-1.330353, 7.122144, 6.903745));       // RIGHT_EYEBROW_LEFTr
    model_points.push_back(cv::Point3d(-6.825897, 6.760612, 4.402142));        // RIGHT_EYEBROW_RIGHT
    model_points.push_back(cv::Point3d(5.311432, 5.485328, 3.987654));      // LEFT_EYE_LEFT
    model_points.push_back(cv::Point3d(1.789930, 5.393625, 4.413414));       // LEFT_EYE_RIGHT
    model_points.push_back(cv::Point3d(-1.789930, 5.393625, 4.413414));               // RIGHT_EYE_LEFT
    model_points.push_back(cv::Point3d(-5.311432, 5.485328, 3.987654));          // RIGHT_EYE_RIGHT
    model_points.push_back(cv::Point3d(2.005628, 1.409845, 6.165652));       // NOSE_LEFT
    model_points.push_back(cv::Point3d(-2.005628, 1.409845, 6.165652));        // NOSE_RIGHT
    model_points.push_back(cv::Point3d(2.774015, -2.080775, 5.048531));      // MOUTH_LEFT
    model_points.push_back(cv::Point3d(-2.774015, -2.080775, 5.048531));       // MOUTH_RIGHT
    model_points.push_back(cv::Point3d(0.000000, -3.116408, 6.097667));      // LOWER_LIP
    model_points.push_back(cv::Point3d(0.000000, -7.415691, 4.070434));       // CHIN

    //double end1 = ncnn::get_current_time();
    //double start2 = ncnn::get_current_time();
    //cv::resize(icon_head0, icon_head0, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    //cv::resize(icon_head1, icon_head1, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(icon_smoke0, icon_smoke0, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(icon_smoke1, icon_smoke1, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(icon_phone0, icon_phone0, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(icon_phone1, icon_phone1, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(head_0, head_0, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(head_1, head_1, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(head_2, head_2, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    cv::resize(head_3, head_3, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    //cv::resize(icon_sleep0 ,icon_sleep0, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    //cv::resize(icon_sleep1, icon_sleep1, cv::Size(iconsize, iconsize), 0, 0, cv::INTER_AREA);
    //double end2 = ncnn::get_current_time();
    //double start3 = ncnn::get_current_time();
            
    ncnn::Net pfld;
    pfld.load_param(param_path);
    pfld.load_model(bin_path);
    //UltraFace ultraface(bin_path2, param_path2, 320, 240, 1, 0.7,0.6);
    //double end3 = ncnn::get_current_time();
    //double start4 = ncnn::get_current_time();
                

    //cv::Mat frame_f;
    cv::Mat frame_b;
    cv::Mat frame_recong;
    
    
    
    
    
  if (!parse_args(argc, argv, wts_name, engine_name, is_p6, gd, gw, img_dir)) {
    std::cerr << "arguments not right!" << std::endl;
    std::cerr << "./yolov5_det -s [.wts] [.engine] [n/s/m/l/x/n6/s6/m6/l6/x6 or c/c6 gd gw]  // serialize model to plan file" << std::endl;
    std::cerr << "./yolov5_det -d [.engine] ../images  // deserialize plan file and run inference" << std::endl;
    return -1;
  }

  // Create a model using the API directly and serialize it to a file
  if (!wts_name.empty()) {
    serialize_engine(kBatchSize, is_p6, gd, gw, wts_name, engine_name);
    return 0;
  }

  // Deserialize the engine from file
  IRuntime* runtime = nullptr;
  ICudaEngine* engine = nullptr;
  IExecutionContext* context = nullptr;
  deserialize_engine(engine_name, &runtime, &engine, &context);
  cudaStream_t stream;
  CUDA_CHECK(cudaStreamCreate(&stream));

  // Init CUDA preprocessing
  cuda_preprocess_init(kMaxInputImageSize);

  // Prepare cpu and gpu buffers
  float* gpu_buffers[2];
  float* cpu_output_buffer = nullptr;
  prepare_buffers(engine, &gpu_buffers[0], &gpu_buffers[1], &cpu_output_buffer);

  // Read images from directory
    std::vector<std::string> file_names;
   // if (read_files_in_dir(img_dir.c_str(), file_names) < 0) {
   //     std::cerr << "read_files_in_dir failed." << std::endl;
   //     return -1;
    //}



    cap.set(cv::CAP_PROP_FRAME_WIDTH , 1920);
    cap.set(cv::CAP_PROP_FRAME_HEIGHT ,1080);
    cap.set(cv::CAP_PROP_FOURCC, cv::VideoWriter::fourcc('M', 'J', 'P', 'G'));
    cv::Mat img;
    
    //can
    can_receive(car);
    
    car->meeting = false;
    
    
  // batch predict
    //for (size_t i = 0; i < file_names.size(); i += kBatchSize) {
    for(;true;){
      if(car->meeting)
        printf("!!!!!!!!!!!!!!!!!!!!!on\n");
      else
        printf("!!!!!!!!!!!!!!!!!!!!!off\n");
      if (cameraActive && !cap.isOpened()) {
		// 初始化相機
		    sleep(3);
		    cap.open(0,cv::CAP_V4L2);
		    cap.set(cv::CAP_PROP_BUFFERSIZE, 3);
		    cap.set(cv::CAP_PROP_FRAME_WIDTH , 1920);
		    cap.set(cv::CAP_PROP_FRAME_HEIGHT ,1080);
		    cap.set(cv::CAP_PROP_FOURCC, cv::VideoWriter::fourcc('M', 'J', 'P', 'G'));
        if (!cap.isOpened()) {
        std::cerr << "無法打開相機" << std::endl;
        break;
        }
        std::cout << "相機啟動成功" << std::endl;
	}
    	if(car->meeting){
    		cameraActive = false;
    		if (cap.isOpened()) {
                	cap.release();
        }
    	}
    	else{
    		auto start = std::chrono::system_clock::now();
        cameraActive = true;
		//people = 0;
		//cap.read(img);
		// Get a batch of images
		std::vector<cv::Mat> img_batch;
		//std::vector<std::string> img_name_batch;
		//for (size_t i = 0; i < kBatchSize; i++) {
		//cv::Mat img = cv::imread(img_dir + "/" + file_names[j]);
		cap.read(img);
    if (cameraActive && img.empty()) {
		    std::cerr << "警告：捕獲到的幀為空，跳過該幀處理" << std::endl;
		    usleep(10000); // 等待10毫秒後重試
		    continue;
    }
		cv::resize(img,img, cv::Size(1280,720),0,0,cv::INTER_AREA);
		cv::flip(img, img, 1);
		img_batch.push_back(img);
		//img_name_batch.push_back(file_names[j]);
		//}
		
		head_f = true;
		heads_f =false;
		heads_f2=false;
		smoke_f = false;
		phone_f = false;
		smoke_f2 = false;
		phone_f2 = false;
		sleep_f = true;
		sleep2_f = true;
		sound_f = true;
		light_f = true;
		temperature_f = true;

		// Preprocess
		cuda_batch_preprocess(img_batch, gpu_buffers[0], kInputW, kInputH, stream);

		// Run inference
		
		infer(*context, stream, (void**)gpu_buffers, cpu_output_buffer, kBatchSize);

		// NMS
		std::vector<std::vector<Detection>> res_batch;
		batch_nms(res_batch, cpu_output_buffer, img_batch.size(), kOutputSize, kConfThresh, kNmsThresh);

		

		
		

		
		

		//printf("%u %u %u %u\n",head_f,sleep_f,smoke_f,phone_f,sleep2_f);

		        
		    
		    //}
		    /*
		    else{
		        for(ix = 0;ix<60;ix++){
		            for(jx = 0;jx<60;jx++){
		                cv::Vec3b &rgb_sleep2 = sleep2.at<cv::Vec3b>(ix, jx);
		                if (rgb_sleep2[1]+rgb_sleep2[2] >90 )
		                    frame_f.at<cv::Vec3b>(ix+10, jx+10) = sleep2.at<cv::Vec3b>(ix, jx);
		            }
		        }       
		    }
		    */
		
		//else{
	     //   cv::putText(frame_f, "No face detected", cv::Point(10, 20), cv::FONT_HERSHEY_COMPLEX, 0.6, cv::Scalar(0, 0, 255),2);
	     //   }




		// Save images
		//for (size_t j = 0; j < img_batch.size(); j++) {
		//  cv::imwrite("5566.jpg", img_batch[j]);
		//}
		if(res_batch[0].size()!= NULL){
			//background  = cv::imread("icon/background.png");
		    // Draw bounding boxes
		    //datection_f(img_batch, pfld,res_batch);
		    draw_bbox(img_batch, res_batch);
		    
        if(fflag)
		    pthread_create(&filew, NULL, file_thread_1,NULL);
		    /*
		    std::vector<Detection> objects_face;
		    auto& res = res_batch[0];
			for(size_t i = 0; i < res.size(); i++)
		    {
				Detection obj = res[i];		
				if(obj.conf> 0.75f && !(obj.class_id))
			{
					objects_face.emplace_back(obj);
					//cout << obj.prob << endl << obj.label<<endl;
				}
			}
			if(objects_face.size()>1)
				sort(objects_face.begin(), objects_face.end(), cmpArea);
		  people = objects_face.size();
		    */
		    
		    
		    	
		    	
		    	//pthread_create(&filew, NULL, file_thread_2,NULL);
		   
		    	
		    //datection_f(img_batch, pfld,res_batch);
		    /*
		    if(soundswitch){
		      switch(sound_select){
		        case 0:
		          pthread_create(&player, NULL, play_thread, (void*)&d1[sound_select]);
		        break;
		        case 1:
		          pthread_create(&player, NULL, play_thread, (void*)&d1[sound_select]);
		        break;
		        case 2:
		          pthread_create(&player, NULL, play_thread, (void*)&d1[sound_select]);
		        break;
		        case 3:
		          soundswitch = false;
		          pthread_create(&player, NULL, play_thread, (void*)&d1[sound_select]);
		        break;
		        default:
		          
		        break;
		      }
		      */
		     /*
		      switch(people){
		      case 0:
		      head=head_0;
		      break;
		      case 1:
		      head=head_1;
		      break;
		      case 2:
		      head=head_2;
		      break;
		      case 3:
		      head=head_3;
		      break;
		      default:
		      head=head_0;
		      break;
		      
		      
		      }
		      
		      if(*pho){
		        phone = icon_phone0;
		      }
		      else{
		          phone = icon_phone1;
		      }
		      if(smoke_f){
		        smoke = icon_smoke0;
		      }
		      else{
		        smoke = icon_smoke1;
		      }
		      */
		      /*
		      if(sleep_f){
		        sleep1 = icon_sleep0;
		      }
		      else{
		          sleep1 = icon_sleep1;
		      }
		      if(head_f){
		        head = icon_head0;
		      }
		      else{
		          head = icon_head1;
		      }
		      if(sleep2_f){
		          sleep2=icon_sleep0;
		      }
		      else{
		          sleep2=icon_sleep1;
		      }
		      pthread_create(&filew, NULL, file_thread_1,NULL);
		      
		    }
	*/

		    //printf("%d\n",*pho);
	       // for(int i=0;i<img_batch.size();i++){
		    //icon_stick(background);    
		}
		else{
		    cv::putText(img_batch[0], "No face detected", cv::Point(20, 60), cv::FONT_HERSHEY_COMPLEX, 1.5, cv::Scalar(0, 0, 255),2);
		}
	      auto end = std::chrono::system_clock::now();
	      //std::cout << "inference time: " << std::chrono::duration_cast<std::chrono::milliseconds>(end - start).count() << "ms" << std::endl;
	      //cv::putText(img_batch[0] ,"FPS:" + std::to_string(int(1/(std::chrono::duration_cast<std::chrono::milliseconds>(end - start).count()*0.001))), cv::Point(img_batch[0].cols-290, img_batch[0].rows-40), cv::FONT_HERSHEY_COMPLEX, 1.2, cv::Scalar(0, 0, 255),2);
	      camera(img_batch[0]);
	     //printf("people:%d\n",people);
	       // }
    	
    	
    	
    	}
        
        
        

    }
 // }
 
 
 

  // Release stream and buffers
  cudaStreamDestroy(stream);
  CUDA_CHECK(cudaFree(gpu_buffers[0]));
  CUDA_CHECK(cudaFree(gpu_buffers[1]));
  delete[] cpu_output_buffer;
  cuda_preprocess_destroy();
  // Destroy the engine
  context->destroy();
  engine->destroy();
  runtime->destroy();

  // Print histogram of the output distribution
  // std::cout << "\nOutput:\n\n";
  // for (unsigned int i = 0; i < kOutputSize; i++) {
  //   std::cout << prob[i] << ", ";
  //   if (i % 10 == 0) std::cout << std::endl;
  // }
  // std::cout << std::endl;

  return 0;
}

