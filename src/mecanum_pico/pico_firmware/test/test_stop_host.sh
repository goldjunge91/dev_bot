#!/usr/bin/env bash
# Host-only regression test for the real command parser, PID loop and watchdog.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -f "$tmp"/{Arduino.h,imu_driver.h,test.cpp,pid.o,test}; rmdir "$tmp"' EXIT
cat > "$tmp/Arduino.h" <<'EOF'
#include <cstdint>
using absolute_time_t = long long;
long long tick=0;
long long get_absolute_time(){return tick;}
void sleep_ms(int n){tick+=n*1000;}
long long make_timeout_time_ms(int n){return tick+n*1000;}
long long absolute_time_diff_us(long long a,long long b){return b-a;}
bool time_reached(long long t){return tick>=t;}
long long delayed_by_ms(long long t,int n){return t+n*1000;}
struct MockSerial {
  void printf(const char*,...){}
  void begin(int){}
  int available(){return 0;}
  int read(){return 0;}
  operator bool() const{return true;}
} Serial;
EOF
cat > "$tmp/imu_driver.h" <<'EOF'
struct ImuData {float ax,ay,az,gx,gy,gz;};
bool imu_read(ImuData*){return false;}
void imu_setup(){}
EOF
cat > "$tmp/test.cpp" <<'EOF'
#include "main.cpp"
int pwm[4]={}, counts=0;
void encoder_init_all(){}
void encoder_reset_all(){counts=0;}
int32_t encoder_read(int){return counts;}
void motor_init_all(){}
void motor_set_speed(int i,int speed){pwm[i]=speed;}
void motor_set_all(int a,int b,int c,int d){pwm[0]=a;pwm[1]=b;pwm[2]=c;pwm[3]=d;}
void motor_stop_all(){motor_set_all(0,0,0,0);}
#include <cassert>
#include <initializer_list>
void stopped(){
    assert(!raw_pwm_mode && !moving);
    for(int i=0;i<4;i++){
        assert(pwm[i]==0 && motors_pid[i].target==0 && motors_pid[i].output==0);
    }
}
void advance(int ms){tick+=ms*1000;loop();}
int main(){
    bool used[30]={};
    for(int pin : {FL_PWM_PIN, FL_IN1_PIN, FL_IN2_PIN, FL_ENC_A_PIN, FL_ENC_B_PIN,
                   FR_PWM_PIN, FR_IN1_PIN, FR_IN2_PIN, FR_ENC_A_PIN, FR_ENC_B_PIN,
                   RL_PWM_PIN, RL_IN1_PIN, RL_IN2_PIN, RL_ENC_A_PIN, RL_ENC_B_PIN,
                   RR_PWM_PIN, RR_IN1_PIN, RR_IN2_PIN, RR_ENC_A_PIN, RR_ENC_B_PIN,
                   IMU_CS_PIN, IMU_SCK_PIN, IMU_MOSI_PIN, IMU_MISO_PIN}){
        assert(((pin>=0 && pin<=22) || (pin>=26 && pin<=28)) && !used[pin]);
        used[pin]=true;
    }
    setup();
    assert(AUTO_STOP_MS <= 250);
    handle_command("m 54 54 54 54");
    counts+=10;
    advance(33);
    assert(pwm[0]!=0);
    handle_command("m 0 0 0 0");
    stopped();
    for(int i=0;i<100;++i){handle_command("m 0 0 0 0");advance(33);stopped();}
    advance(3300);
    stopped();
    for(const char* cmd : {"m 54 54 54 54", "o 54 54 54 54"}){
        handle_command(cmd);
        advance(33);
        assert(pwm[0]!=0);
        advance(AUTO_STOP_MS-33);
        stopped();
        handle_command(cmd);
        advance(33);
        handle_command("m 0 0 0 0");
        stopped();
        handle_command(cmd);
        advance(33);
        handle_command("o 0 0 0 0");
        stopped();
        handle_command(cmd);
        advance(33);
        handle_command("m 12");
        stopped();
    }
    handle_command("u 1 1 1 0");
    assert(Ko>0);
    printf("PASS immediate stop, repeated zero, stalled encoder, raw PWM, broken command, timeout\n");
}
EOF
inc="-I$tmp -Isrc -Iinclude -Ilib/encoder -Ilib/Motor_driver -Ilib/mecanum_interface"
gcc $inc -c lib/mecanum_interface/mecanum_controller.c -o "$tmp/pid.o"
g++ -std=c++17 $inc "$tmp/test.cpp" "$tmp/pid.o" -o "$tmp/test"
"$tmp/test"
