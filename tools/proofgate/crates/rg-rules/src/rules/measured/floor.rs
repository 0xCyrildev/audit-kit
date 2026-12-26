pub const Z: f64 = 1.959964;
pub const ERROR_LOWER: f64 = 0.80;
pub const ERROR_MIN_N: u32 = 16;
pub const WARN_LOWER: f64 = 0.50;
pub const WARN_MIN_N: u32 = 10;
pub const COUNT_ONLY_BELOW: u32 = 5;

pub type Level = u8;
pub const NOTE: Level = 0;
pub const WARN: Level = 1;
pub const ERROR: Level = 2;

pub fn wilson(k: u32, n: u32) -> (f64, f64) {
    if n == 0 {
        return (0.0, 1.0);
    }
    let n_f = f64::from(n);
    let p = f64::from(k) / n_f;
    let z2 = Z * Z;
    let denom = 1.0 + z2 / n_f;
    let centre = p + z2 / (2.0 * n_f);
    let margin = Z * ((p * (1.0 - p) + z2 / (4.0 * n_f)) / n_f).sqrt();
    let lo = ((centre - margin) / denom).max(0.0);
    let hi = ((centre + margin) / denom).min(1.0);
    (lo, hi)
}

pub fn level(measured: bool, fresh: bool, tp: u32, fp: u32) -> Level {
    if !measured || !fresh {
        return NOTE;
    }
    let n = tp + fp;
    let (lo, _) = wilson(tp, n);
    if n >= ERROR_MIN_N && lo >= ERROR_LOWER {
        ERROR
    } else if n >= WARN_MIN_N && lo >= WARN_LOWER {
        WARN
    } else {
        NOTE
    }
}
