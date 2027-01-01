//! Windows: icon and version of the executable, as Explorer shows them.

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    #[cfg(windows)]
    if std::env::var_os("CARGO_CFG_WINDOWS").is_some() {
        windows();
    }
}

#[cfg(windows)]
fn windows() {
    let var = |n: &str| std::env::var(n).unwrap();
    let icon = format!(
        "{}/../../packaging/windows/atlante.ico",
        var("CARGO_MANIFEST_DIR")
    )
    .replace('\\', "/");
    println!("cargo:rerun-if-changed={icon}");
    let version = var("CARGO_PKG_VERSION");
    let numbers = format!("{},0", version.replace('.', ","));
    let rc = format!(
        r#"#pragma code_page(65001)
1 ICON "{icon}"
1 VERSIONINFO
FILEVERSION {numbers}
PRODUCTVERSION {numbers}
FILEOS 0x40004
FILETYPE 1
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "041004B0"
    BEGIN
      VALUE "CompanyName", "Martini Multimedia s.a.s."
      VALUE "FileDescription", "Atlante"
      VALUE "FileVersion", "{version}"
      VALUE "InternalName", "atlante"
      VALUE "LegalCopyright", "© 2026 Martini Multimedia s.a.s. GNU GPL 3 o successiva"
      VALUE "OriginalFilename", "atlante.exe"
      VALUE "ProductName", "Atlante"
      VALUE "ProductVersion", "{version}"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x0410, 0x04B0
  END
END
"#
    );
    let file = std::path::Path::new(&var("OUT_DIR")).join("atlante.rc");
    std::fs::write(&file, rc).unwrap();
    embed_resource::compile(&file, embed_resource::NONE)
        .manifest_required()
        .unwrap();
}
