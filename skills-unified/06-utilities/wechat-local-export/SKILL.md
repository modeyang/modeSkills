---
name: wechat-local-export
description: >
  macOS 上导出微信本地数据（聊天记录、图片原图）。Use when the user asks 导出微信聊天/微信记录/
  存微信图片/wechat export/把微信消息存下来. 先判目标 app 是否官方签名：hardened runtime 且无
  get-task-allow 时取钥必失败，直接转 GUI 采集（CGEvent 像素滚动 + 截图 + 剪贴板取原图）。
  不用于重签 app、不落密钥、不把聊天原文写进知识库。
metadata:
  version: 1.0.0
  tags: [wechat, macos, gui-automation, cgevent, data-export]
---

# wechat-local-export

## 何时用 / 何时不用

用：要把微信本地聊天记录或图片批量导出来，目标机器是 macOS，微信是官方发行版。
不用：目标 app 已被自己 ad-hoc 重签过、且已确认可取钥（那种情况直接 `wx init` → `wx export` 更快）；也不要为了导出而重签官方 app（tcc 权限会被重置）。

## 30 秒前置判断

```bash
codesign -dv /Applications/WeChat.app 2>&1 | grep -E 'flags|Runtime'
```

- 输出含 `flags=0x10000(runtime)` → hardened runtime。再确认没有 `get-task-allow`（官方版都没有）。
- 判定：**不可解密**。内核会给出 `macOSTaskPolicy: ... doesn't have get-task-allow ...` 一类日志，`task_for_pid` 恒为 `kr=5`。
- 不必再试：sudo、换终端转发、自建二进制带 `com.apple.security.cs.debugger` 签名。「隐私与安全性 → 开发者工具」开关与此无关。

判定为不可解密 → 直接进 GUI 采集；不要反复重试取钥。

## wx-cli（仅当已被允许解密时）

```bash
cd ~/opensrc/wx-cli-again && cargo build --release      # 得到 wx 0.6.3；npm 0.3.0 缺 doctor
cat ~/.wx-cli/config.json                                # db_dir 指向 xwechat_files/<账号>/db_storage
target/release/wx init && target/release/wx export --help
```

多账号按 `.db` 最新 mtime 选；`wx init` 自动检测在 sudo 下会失败，手写 `config.json` 绕过。

## GUI 采集标准流程

1. 目标窗口置前并固定尺寸；关掉会抢焦点的自动任务（Orca/Warp 都可能抢）。
2. 像素滚动（微信对 line 单位无响应），**正 dy = 更旧**：

```bash
S=skills-unified/06-utilities/wechat-local-export/assets
cc -O2 -framework ApplicationServices -o /tmp/cgx $S/cgx.c   # 或直接用自带二进制
/tmp/cgx scrollpix 0 800 6 900 600     # dx dy n x y
```

3. 每屏截图落盘（`screencapture -x`）。
4. 需要文字：`Cmd+A` → `Cmd+C` → 剪贴板文本落盘，比 OCR 准。
5. 缺屏补救：记录滚动计数，回滚到缺失位置重截。

## 图片原图导出

```bash
S=skills-unified/06-utilities/wechat-local-export/assets
$S/wxclip-save /tmp/wx-img-001.png
shasum /tmp/wx-img-00*.png | awk '{print $1}' | sort | uniq -d   # 有输出=重复，剪贴板残留
```

流程：预览打开 → 窗内再点一次（确保焦点在图上）→ `Cmd+C` → 剪贴板 `«class PNGf»` 落盘 → `Cmd+W` 关闭预览 → `shasum` 去重。

## 坑清单

| 坑 | 做法 |
| --- | --- |
| 其他 app 抢焦点，`Cmd+F` 打错窗口 | 按键前显式激活目标 app，动作后校验前台进程 |
| 输入法把 `bar 德扑` 变「把人」 | 切英文输入法，或粘贴代替键入 |
| 全角括号紧贴变量名 → `unbound variable` | 写 `"${Y}（..."` |
| `mapfile`/`readarray` 不存在（macOS bash 3.2） | 改用 `while IFS= read -r` |
| 剪贴板残留旧图 | 每次 `shasum` 比对，相同则丢弃重取 |
| 滚动几乎不动 | 用 `scrollpix` 像素参数，不用 line |

## 附录 A：cgx（真实源码）

源码随技能附带：`assets/cgx.c`（2,387 B，可直接编译）。能力：`click x y`、`drag x1 y1 x2 y2`、`scroll <lines> x y`（line 单位，对微信无效）、`scrollpix dx dy n x y`（像素单位，驱动微信用这个）、`key <keycode>`。

```c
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
```

编译：`cc -O2 -framework ApplicationServices -o cgx cgx.c`。需要辅助功能授权（发事件的一方，不是被操作的一方）。

注：`scrollpix` 的 `dy` 正负与方向关系按本次实测记录（正 dy = 更旧）；源码本身不解释方向，对着微信试一次确认更稳。

## 附录 B：wxclip-save

已随技能附带 `assets/wxclip-save`（bash + osascript）：对 WeChat 发 `Cmd+C`，从剪贴板取 `«class PNGf»` 写盘，再发 `Esc`/`Cmd+W` 关预览，成功打印 `SAVED <name> <bytes>`，失败打印 `FAIL <path>`。

## 不做

- 不重签官方 app（tcc 权限会被重置）。
- 不把密钥写入仓库、日志或知识库页面。
- 不把聊天原文入库或贴进公开页；导出物只留在本机指定目录。
