#include <libusb.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
static libusb_device_handle *p;
static unsigned char in[64];
static int trx(unsigned char *a,int n){
 int actual=0,ret=libusb_bulk_transfer(p,4,a,n,&actual,1000);
 if(ret||actual!=n){fprintf(stderr,"send %d %d\n",ret,actual);exit(2);}
 memset(in,0,64);
 ret=libusb_bulk_transfer(p,0x85,in,64,&actual,1000);
 if(ret||actual<2||in[0]!=a[0]){fprintf(stderr,"recv %d %d %x\n",ret,actual,*in);exit(2);}
 return actual;
}
#define send(...) trx((unsigned char[]){__VA_ARGS__},sizeof((unsigned char[]){__VA_ARGS__}))
int main(void){
 if(!getenv("PROBE_SN"))return 1;
 if(libusb_init(NULL))return 1;
 libusb_device **list; ssize_t n=libusb_get_device_list(NULL,&list);
 for(ssize_t j=0;j<n;j++){
  struct libusb_device_descriptor d;
  if(libusb_get_device_descriptor(list[j],&d)||d.idVendor!=0x2e8a||d.idProduct!=0x000c)continue;
  if(libusb_open(list[j],&p))continue;
  unsigned char sn[128]={0};
  if(libusb_get_string_descriptor_ascii(p,d.iSerialNumber,sn,127)>0 && !strcmp((char*)sn,getenv("PROBE_SN")))break;
  libusb_close(p);p=NULL;
 }
 if(!p||libusb_claim_interface(p,0)){puts("No matching probe");return 1;}
 for(int k=0;k<8;k++){
   int n=send(0x81);
   if(n<23 || in[1]!=0x53){printf("wrong device reply n=%d second=%02x\n",n,in[1]);return 4;}
   printf("%d initial=%x ",k,in[2]);
   for(int m=0;m<4;m++){
      printf(" %d:",m);
      for(int j=0;j<5;j++)printf("%x",in[3+m*5+j]);
   }
   puts("");
   usleep(30000);
 }
 libusb_release_interface(p,0);libusb_close(p);libusb_free_device_list(list,1);libusb_exit(NULL);
 return 0;
}
