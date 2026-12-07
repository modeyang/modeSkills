#include <ApplicationServices/ApplicationServices.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
static void post(CGEventType t, CGPoint p, CGMouseButton b) {
  CGEventRef e = CGEventCreateMouseEvent(NULL, t, p, b);
  CGEventPost(kCGHIDEventTap, e); CFRelease(e);
}
int main(int argc, char**argv){
  if(argc<2) return 2;
  if(!strcmp(argv[1],"click") && argc>=4){
    CGPoint p=CGPointMake(atof(argv[2]),atof(argv[3]));
    post(kCGEventMouseMoved,p,kCGMouseButtonLeft); usleep(120000);
    post(kCGEventLeftMouseDown,p,kCGMouseButtonLeft); usleep(60000);
    post(kCGEventLeftMouseUp,p,kCGMouseButtonLeft); return 0;
  }
  if(!strcmp(argv[1],"drag") && argc>=6){
    CGPoint a=CGPointMake(atof(argv[2]),atof(argv[3]));
    CGPoint b=CGPointMake(atof(argv[4]),atof(argv[5]));
    post(kCGEventMouseMoved,a,kCGMouseButtonLeft); usleep(120000);
    post(kCGEventLeftMouseDown,a,kCGMouseButtonLeft); usleep(80000);
    int steps=24;
    for(int i=1;i<=steps;i++){
      CGPoint p=CGPointMake(a.x+(b.x-a.x)*i/steps, a.y+(b.y-a.y)*i/steps);
      post(kCGEventLeftMouseDragged,p,kCGMouseButtonLeft); usleep(18000);
    }
    post(kCGEventLeftMouseUp,b,kCGMouseButtonLeft); return 0;
  }
  if(!strcmp(argv[1],"scroll") && argc>=5){
    int lines=atoi(argv[2]); CGPoint p=CGPointMake(atof(argv[3]),atof(argv[4]));
    post(kCGEventMouseMoved,p,kCGMouseButtonLeft); usleep(80000);
    CGEventRef s=CGEventCreateScrollWheelEvent(NULL,kCGScrollEventUnitLine,1,lines);
    CGEventSetLocation(s,p); CGEventPost(kCGHIDEventTap,s); CFRelease(s); return 0;
  }
  if(!strcmp(argv[1],"scrollpix") && argc>=6){
    double dx=atof(argv[2]), dy=atof(argv[3]); int n=atoi(argv[4]);
    CGPoint p=CGPointMake(atof(argv[5]),atof(argv[6]));
    post(kCGEventMouseMoved,p,kCGMouseButtonLeft); usleep(100000);
    for(int i=0;i<n;i++){
      CGEventRef s=CGEventCreateScrollWheelEvent(NULL,kCGScrollEventUnitPixel,2,(int32_t)dy,(int32_t)dx);
      CGEventSetLocation(s,p); CGEventPost(kCGHIDEventTap,s); CFRelease(s); usleep(15000);
    }
    return 0;
  }
  if(!strcmp(argv[1],"key") && argc>=3){
    CGKeyCode kc=(CGKeyCode)atoi(argv[2]);
    CGEventRef k=CGEventCreateKeyboardEvent(NULL,true,kc); CGEventPost(kCGHIDEventTap,k); CFRelease(k);
    usleep(40000);
    CGEventRef u=CGEventCreateKeyboardEvent(NULL,false,kc); CGEventPost(kCGHIDEventTap,u); CFRelease(u); return 0;
  }
  return 2;
}
