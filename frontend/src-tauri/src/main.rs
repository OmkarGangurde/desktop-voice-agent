#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::{SocketAddr, TcpStream};
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Duration;
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Emitter, LogicalPosition, Manager,
};
use tauri_plugin_autostart::{ManagerExt, MacosLauncher};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x08000000;

struct SidecarState(Mutex<Option<Child>>);

fn port_8000_alive() -> bool {
    let addr: SocketAddr = "127.0.0.1:8000".parse().unwrap();
    TcpStream::connect_timeout(&addr, Duration::from_millis(250)).is_ok()
}

fn spawn_python_sidecar(app: &tauri::AppHandle) -> Option<Child> {
    // Prevent duplicate zombie sidecars if already listening on 127.0.0.1:8000
    if port_8000_alive() {
        return None;
    }
    let mut candidates = Vec::new();
    if let Ok(res_dir) = app.path().resource_dir() {
        candidates.push(res_dir.join("voice-agent-backend").join("voice-agent-backend.exe"));
    }
    if let Ok(exe_dir) = std::env::current_exe().and_then(|p| {
        p.parent()
            .map(|d| d.to_path_buf())
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotFound, "no parent"))
    }) {
        candidates.push(exe_dir.join("voice-agent-backend").join("voice-agent-backend.exe"));
    }

    let sidecar_exe = candidates.into_iter().find(|p| p.exists())?;
    let mut cmd = Command::new(sidecar_exe);
    cmd.args(["--host", "127.0.0.1", "--port", "8000"]);
    #[cfg(target_os = "windows")]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd.spawn().ok()
}

fn kill_sidecar(state: &SidecarState) {
    if let Ok(mut guard) = state.0.lock() {
        if let Some(mut child) = guard.take() {
            let pid = child.id();
            #[cfg(target_os = "windows")]
            {
                let _ = Command::new("taskkill")
                    .args(["/PID", &pid.to_string(), "/T", "/F"])
                    .creation_flags(CREATE_NO_WINDOW)
                    .status();
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

fn position_island_top_center(app: &tauri::AppHandle) {
    if let Some(island) = app.get_webview_window("island") {
        if let Ok(Some(monitor)) = island.current_monitor() {
            let scale = monitor.scale_factor();
            let area = monitor.work_area();
            let logical_w = area.size.width as f64 / scale;
            let logical_x = area.position.x as f64 / scale;
            let logical_y = area.position.y as f64 / scale;
            let island_w = 144.0;
            let x = logical_x + (logical_w - island_w) / 2.0;
            let y = logical_y + 6.0;
            let _ = island.set_position(LogicalPosition::new(x, y));
        }
    }
}

#[tauri::command]
fn prepare_for_update(app: tauri::AppHandle) -> bool {
    kill_sidecar(&app.state::<SidecarState>());
    #[cfg(target_os = "windows")]
    {
        let _ = Command::new("taskkill")
            .args(["/IM", "voice-agent-backend.exe", "/T", "/F"])
            .creation_flags(CREATE_NO_WINDOW)
            .status();
        // Wait until Windows actually removes the sidecar & releases vcruntime140.dll handles
        for _ in 0..10 {
            let running = Command::new("tasklist")
                .args(["/FI", "IMAGENAME eq voice-agent-backend.exe", "/NH"])
                .creation_flags(CREATE_NO_WINDOW)
                .output()
                .ok()
                .map(|o| String::from_utf8_lossy(&o.stdout).to_lowercase().contains("voice-agent-backend.exe"))
                .unwrap_or(false);
            if !running {
                break;
            }
            std::thread::sleep(Duration::from_millis(400));
            let _ = Command::new("taskkill")
                .args(["/IM", "voice-agent-backend.exe", "/T", "/F"])
                .creation_flags(CREATE_NO_WINDOW)
                .status();
        }
        std::thread::sleep(Duration::from_millis(600));
    }
    true
}

#[cfg(target_os = "windows")]
extern "system" {
    fn SetWindowPos(
        hwnd: isize,
        hwnd_insert_after: isize,
        x: i32,
        y: i32,
        cx: i32,
        cy: i32,
        flags: u32,
    ) -> i32;
}

/// Move and resize the frameless Dynamic Island in ONE atomic Win32 DWM frame
/// so it blooms symmetrically from top-center with zero top-left jump or lag.
#[tauri::command]
fn set_island_bounds(app: tauri::AppHandle, x: f64, y: f64, w: f64, h: f64) -> bool {
    if let Some(island) = app.get_webview_window("island") {
        let scale = island
            .current_monitor()
            .ok()
            .flatten()
            .map(|m| m.scale_factor())
            .unwrap_or(1.0);
        let x_px = (x * scale).round() as i32;
        let y_px = (y * scale).round() as i32;
        let w_px = (w * scale).round().max(1.0) as i32;
        let h_px = (h * scale).round().max(1.0) as i32;
        #[cfg(target_os = "windows")]
        {
            if let Ok(hwnd) = island.hwnd() {
                // SWP_NOZORDER (0x0004) | SWP_NOACTIVATE (0x0010)
                let ok = unsafe { SetWindowPos(hwnd.0 as isize, 0, x_px, y_px, w_px, h_px, 0x0014) };
                return ok != 0;
            }
        }
        let _ = island.set_position(LogicalPosition::new(x, y));
        let _ = island.set_size(tauri::LogicalSize::new(w, h));
        return true;
    }
    false
}

#[tauri::command]
fn toggle_dashboard(app: tauri::AppHandle) -> bool {
    if let Some(win) = app.get_webview_window("main") {
        let visible = win.is_visible().unwrap_or(false);
        if visible {
            let _ = win.hide();
            return false;
        } else {
            let _ = win.show();
            let _ = win.unminimize();
            let _ = win.set_focus();
            return true;
        }
    }
    false
}

#[tauri::command]
fn open_setup_dashboard(app: tauri::AppHandle) -> bool {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.unminimize();
        let _ = win.set_focus();
        let _ = win.emit("navigate_route", "/onboarding/");
        return true;
    }
    false
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let start_hidden = args.iter().any(|a| a == "--hidden");

    tauri::Builder::default()
        .manage(SidecarState(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![toggle_dashboard, open_setup_dashboard, set_island_bounds, prepare_for_update])
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| {
            // Strictly keep ONE main window and ONE island window alive
            if let Some(win) = app.get_webview_window("main") {
                let _ = win.show();
                let _ = win.unminimize();
                let _ = win.set_focus();
            }
            if let Some(island) = app.get_webview_window("island") {
                let _ = island.show();
            }
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec!["--hidden"]),
        ))
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .setup(move |app| {
            let handle = app.handle().clone();

            // Release builds auto-register hidden Windows startup (Dynamic Island only at login!)
            // and spawn the bundled CPU-only Python sidecar safely.
            if !cfg!(debug_assertions) {
                let _ = app.autolaunch().enable();
                if let Some(child) = spawn_python_sidecar(&handle) {
                    if let Ok(mut guard) = app.state::<SidecarState>().0.lock() {
                        *guard = Some(child);
                    }
                }
            }

            position_island_top_center(&handle);

            // Launch at Windows startup (--hidden) shows ONLY the Dynamic Island pill
            if start_hidden {
                if let Some(main_win) = app.get_webview_window("main") {
                    let _ = main_win.hide();
                }
            }

            // System tray menu
            let open_i = MenuItem::with_id(app, "open", "Toggle Dashboard", true, None::<&str>)?;
            let toggle_i = MenuItem::with_id(app, "toggle_island", "Toggle Dynamic Island", true, None::<&str>)?;
            let quit_i = MenuItem::with_id(app, "quit", "Exit Completely", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open_i, &toggle_i, &quit_i])?;

            let mut tray_builder = TrayIconBuilder::new()
                .menu(&menu)
                .tooltip("Mama Voice Assistant")
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "open" => {
                        if let Some(win) = app.get_webview_window("main") {
                            if win.is_visible().unwrap_or(false) {
                                let _ = win.hide();
                            } else {
                                let _ = win.show();
                                let _ = win.unminimize();
                                let _ = win.set_focus();
                            }
                        }
                    }
                    "toggle_island" => {
                        if let Some(island) = app.get_webview_window("island") {
                            if island.is_visible().unwrap_or(false) {
                                let _ = island.hide();
                            } else {
                                let _ = island.show();
                            }
                        }
                    }
                    "quit" => {
                        kill_sidecar(&app.state::<SidecarState>());
                        app.exit(0);
                    }
                    _ => {}
                });

            if let Some(icon) = app.default_window_icon() {
                tray_builder = tray_builder.icon(icon.clone());
            }
            tray_builder.build(app)?;

            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the main dashboard hides to tray so ONLY the Dynamic Island stays alive
            if window.label() == "main" {
                if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error building Mama Tauri application")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                kill_sidecar(&app_handle.state::<SidecarState>());
            }
        });
}
