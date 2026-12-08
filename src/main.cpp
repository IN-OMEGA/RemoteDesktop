#include "Diagnostics/SystemInfo.h"
#include "ScreenCapture/DesktopDuplication.h"
#include <windows.h>
#include <string>
int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR,int){
 auto s=remotecore::collect_system_info();
 auto c=remotecore::run_capture_diagnostic(60,5);
 std::wstring m=L"RemoteCore — diagnostics\n\nSystem: "+s.windows+L"\n\nGPU : "+s.gpu+L"\n\nDisplays: "+s.displays+L"\n\nCapture : "+std::to_wstring(c.width)+L" x "+std::to_wstring(c.height)+L"\nFrames: "+std::to_wstring(c.frames)+L" ("+std::to_wstring(c.fps)+L" FPS)\nAverage capture time: "+std::to_wstring(c.acquisition_ms)+L" ms\nEstimated dropped frames: "+std::to_wstring(c.dropped)+L"\nError: "+(c.error.empty()?L"None":c.error)+L"\n\nNVENC : "+s.nvenc;
 MessageBoxW(nullptr,m.c_str(),L"RemoteCore",MB_OK|MB_ICONINFORMATION);return 0;
}
