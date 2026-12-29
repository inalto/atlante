//! `atlante-pack build [--raw dir] [--extra-raw dir]... [--no-extra-raw] [--curated dir] [--wikidata dir] [--ta2 file] [--out file] [--report file]`
//! `atlante-pack info [pack] [--json file]`

use atlante_pack::build::{self, BuildArgs};
use std::path::{Path, PathBuf};

const USAGE: &str = "usage:
  atlante-pack build [--raw DIR] [--extra-raw DIR]... [--no-extra-raw] [--curated DIR] [--wikidata DIR] [--ta2 FILE] [--out FILE] [--report FILE]
  atlante-pack info [PACK] [--json CONTENT_OUT.json]
Defaults are relative to the repository root: build-data/raw (+ every build-data/raw_* folder with a manifest), data/curated, data/wikidata,
build-data/sources/zanatomy/TA2.csv, assets/atlante.pack, build-data/pack_report.json.
--extra-raw replaces the default extra export (repeat it for several; the same folder is loaded once);
--no-extra-raw builds from --raw alone.";

/// Repository root: the current directory if it looks like one, else the
/// workspace this binary was built from.
fn repo_root() -> PathBuf {
    if let Ok(cwd) = std::env::current_dir() {
        if cwd.join("data").join("curated").is_dir() && cwd.join("crates").is_dir() {
            return cwd;
        }
    }
    Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("..")
}

/// Every export beside the main one: `build-data/raw_*`, in name order.
fn default_extra(root: &Path) -> Vec<PathBuf> {
    let mut dirs: Vec<PathBuf> = std::fs::read_dir(root.join("build-data"))
        .into_iter()
        .flatten()
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| {
            p.file_name()
                .is_some_and(|n| n.to_string_lossy().starts_with("raw_"))
                && p.join("manifest.json").is_file()
        })
        .collect();
    dirs.sort();
    dirs
}

/// Drops repeated folders (compared by canonical path, so `a/b` and
/// `./a/b` count once), keeping the first occurrence.
fn dedup_dirs(dirs: Vec<PathBuf>) -> Vec<PathBuf> {
    let mut seen = std::collections::HashSet::new();
    dirs.into_iter()
        .filter(|d| seen.insert(std::fs::canonicalize(d).unwrap_or_else(|_| d.clone())))
        .collect()
}

fn main() {
    match real_main() {
        Ok(code) => std::process::exit(code),
        Err(e) => {
            eprintln!("error: {e:#}");
            std::process::exit(1);
        }
    }
}

fn real_main() -> anyhow::Result<i32> {
    let mut args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args.iter().any(|a| a == "-h" || a == "--help") {
        println!("{USAGE}");
        return Ok(if args.is_empty() { 2 } else { 0 });
    }
    let cmd = args.remove(0);
    let root = repo_root();
    match cmd.as_str() {
        "build" => {
            let mut b = BuildArgs {
                raw: root.join("build-data/raw"),
                extra_raw: default_extra(&root),
                curated: root.join("data/curated"),
                wikidata: root.join("data/wikidata"),
                ta2: root.join("build-data/sources/zanatomy/TA2.csv"),
                out: root.join("assets/atlante.pack"),
                report: root.join("build-data/pack_report.json"),
            };
            let mut explicit_extra: Option<Vec<PathBuf>> = None;
            let mut it = args.into_iter();
            while let Some(flag) = it.next() {
                if flag == "--no-extra-raw" {
                    explicit_extra = Some(Vec::new());
                    continue;
                }
                let val = it
                    .next()
                    .map(PathBuf::from)
                    .ok_or_else(|| anyhow::anyhow!("{flag} needs a value\n{USAGE}"))?;
                match flag.as_str() {
                    "--raw" => b.raw = val,
                    "--extra-raw" => explicit_extra.get_or_insert_with(Vec::new).push(val),
                    "--curated" => b.curated = val,
                    "--wikidata" => b.wikidata = val,
                    "--ta2" => b.ta2 = val,
                    "--out" => b.out = val,
                    "--report" => b.report = val,
                    _ => anyhow::bail!("unknown option {flag}\n{USAGE}"),
                }
            }
            if let Some(extra) = explicit_extra {
                b.extra_raw = extra;
            }
            let mut dirs = vec![b.raw.clone()];
            dirs.append(&mut b.extra_raw);
            b.extra_raw = dedup_dirs(dirs).split_off(1);
            build::run(&b)?;
            Ok(0)
        }
        "info" => {
            let mut path = None;
            let mut dump = None;
            let mut it = args.into_iter();
            while let Some(a) = it.next() {
                if a == "--json" {
                    dump = Some(it.next().map(PathBuf::from).ok_or_else(|| {
                        anyhow::anyhow!(
                            "--json needs a file
{USAGE}"
                        )
                    })?);
                } else {
                    path = Some(PathBuf::from(a));
                }
            }
            let path = path.unwrap_or_else(|| root.join("assets/atlante.pack"));
            let ok = atlante_pack::info::run(&path, dump.as_deref())?;
            Ok(if ok { 0 } else { 3 })
        }
        _ => {
            eprintln!("unknown command '{cmd}'\n{USAGE}");
            Ok(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repeated_extra_raw_is_loaded_once() {
        let root = repo_root();
        let a = root.join("data").join("curated");
        let b = root.join("data").join(".").join("curated");
        let c = root.join("crates");
        let out = dedup_dirs(vec![a.clone(), b, c.clone(), a.clone()]);
        assert_eq!(out, vec![a, c]);
    }
}
