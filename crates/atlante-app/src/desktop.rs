//! What a desktop program owes the system it runs on: messages when there may
//! be no terminal, and a sign for the installer that it is open.
//!
//! On Windows the app is a GUI program, so opening it does not open a console
//! window. Started from a terminal it still writes there; otherwise an error
//! that stops it is shown in a dialog.

#[cfg(windows)]
mod sys {
    use std::ffi::c_void;
    #[link(name = "kernel32")]
    extern "system" {
        pub fn AttachConsole(process: u32) -> i32;
        pub fn GetStdHandle(which: u32) -> *mut c_void;
        pub fn CreateMutexW(security: *const c_void, owned: i32, name: *const u16) -> *mut c_void;
    }
    #[link(name = "user32")]
    extern "system" {
        pub fn MessageBoxW(w: *mut c_void, text: *const u16, title: *const u16, kind: u32) -> i32;
    }
    pub const PARENT: u32 = u32::MAX;
    pub const STDERR: u32 = -12i32 as u32;
    pub const ICON_ERROR: u32 = 0x10;
}

/// Uses the terminal the app was started from, if any. Call before printing.
pub fn attach() {
    // SAFETY: plain calls without pointers. Redirected output keeps its handle.
    #[cfg(windows)]
    unsafe {
        if sys::GetStdHandle(sys::STDERR).is_null() {
            sys::AttachConsole(sys::PARENT);
        }
    }
}

#[cfg(windows)]
fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain([0]).collect()
}

/// Lets the installer see that Atlante is open and ask to close it, instead of
/// failing on files in use (`AppMutex` in `packaging/windows/atlante.iss`).
pub fn mark_running() {
    // SAFETY: the name ends with a zero and outlives the call. The handle is
    // never closed: Windows does it when the process ends.
    #[cfg(windows)]
    unsafe {
        sys::CreateMutexW(std::ptr::null(), 0, wide("AtlanteInEsecuzione").as_ptr());
    }
}

/// Tells why the app cannot go on.
pub fn fatal(error: &str) {
    eprintln!("Atlante: {error}");
    #[cfg(windows)]
    {
        let (text, title) = (wide(error), wide("Atlante"));
        // SAFETY: both strings end with a zero and outlive the call.
        unsafe {
            if sys::GetStdHandle(sys::STDERR).is_null() {
                let none = std::ptr::null_mut();
                sys::MessageBoxW(none, text.as_ptr(), title.as_ptr(), sys::ICON_ERROR);
            }
        }
    }
}
