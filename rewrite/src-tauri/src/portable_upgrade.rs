//! The current-user installer records only a verified legacy directory, before
//! the installer asks the running Manager to close. Import still occurs in the app.
use product_core::{
    legacy_process, paths, store::verified_portable_root, windows_startup, AppError, Result,
};
use std::{
    collections::BTreeSet,
    fs,
    io::{self, Read, Write},
    path::{Path, PathBuf},
};

fn marker() -> Result<PathBuf> {
    let root = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .ok_or_else(|| AppError::new("migration-source-read", "LOCALAPPDATA is unavailable"))?;
    Ok(root
        .join("io.github.eric-hou1997.tcm")
        .join("portable-upgrade.json"))
}
fn failure(e: impl ToString) -> AppError {
    AppError::new("migration-source-read", e)
}

pub fn remembered() -> Result<Option<PathBuf>> {
    let file = marker()?;
    match fs::symlink_metadata(&file) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(failure(e)),
        Ok(_) => {}
    }
    let mut bytes = Vec::new();
    fs::File::open(paths::checked(&file)?)
        .map_err(failure)?
        .take(131073)
        .read_to_end(&mut bytes)
        .map_err(failure)?;
    if bytes.len() > 131072 {
        return Err(failure("Legacy directory record exceeds size limit"));
    }
    let path: PathBuf = serde_json::from_slice(&bytes)?;
    Ok(Some(path))
}
fn prepare(installer: &Path) -> Result<()> {
    let mut sources = BTreeSet::new();
    let mut consider = |dir: &Path| -> Result<()> {
        if dir
            .join("data/settings.json")
            .try_exists()
            .map_err(failure)?
        {
            sources.insert(verified_portable_root(dir)?);
        }
        Ok(())
    };
    if let Some(dir) = installer.parent() {
        consider(dir)?;
    }
    if let Some(dir) = windows_startup::legacy_portable()? {
        consider(&dir)?;
    }
    for observed in legacy_process::observe()? {
        if let Some(exe) = observed.executable.filter(|e| e.baseline_assets_match) {
            if let Some(dir) = Path::new(&exe.path).parent() {
                consider(dir)?;
            }
        }
    }
    if sources.is_empty() {
        return Ok(());
    }
    if sources.len() != 1 {
        return Err(failure("Multiple legacy libraries found"));
    }
    let source = sources.pop_first().unwrap();
    if let Some(old) = remembered()? {
        return if old == source {
            Ok(())
        } else {
            Err(failure(
                "Legacy library location differs from the recorded upgrade",
            ))
        };
    }
    let file = marker()?;
    let parent = file
        .parent()
        .ok_or_else(|| failure("Missing app data directory"))?;
    fs::create_dir_all(parent).map_err(failure)?;
    let mut staged = tempfile::NamedTempFile::new_in(paths::checked(parent)?).map_err(failure)?;
    staged
        .write_all(&serde_json::to_vec(&source)?)
        .map_err(failure)?;
    staged.as_file().sync_all().map_err(failure)?;
    staged.persist_noclobber(file).map_err(failure)?;
    Ok(())
}

pub fn installer_request() -> Option<i32> {
    let mut args = std::env::args_os().skip(1);
    if args.next().as_deref() != Some(std::ffi::OsStr::new("--locate-portable-upgrade")) {
        return None;
    }
    let result = args
        .next()
        .filter(|_| args.next().is_none())
        .map(PathBuf::from)
        .ok_or_else(|| failure("Missing installer path"))
        .and_then(|path| prepare(&path));
    if let Err(error) = result {
        eprintln!("{}", error.message);
        Some(1)
    } else {
        Some(0)
    }
}
