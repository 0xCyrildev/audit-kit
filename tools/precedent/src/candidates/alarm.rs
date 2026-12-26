use serde::{Deserialize, Serialize};
use std::path::Path;

use super::{Candidate, MAX_JSON_BYTES};

pub const ALARM_CALIBRATION_SCHEMA: &str = "priorart.alarm-calibration/v1";

pub const ALARM_WARNING: &str = "shares a root cause";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AlarmBlock {
    pub score_lo: f64,
    pub score_hi: f64,
    pub n: u64,
    pub k: u64,
    pub value: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AlarmCalibration {
    pub schema: String,
    #[serde(default)]
    pub version: u64,
    pub blocks: Vec<AlarmBlock>,
    pub threshold: Option<f64>,
    #[serde(default)]
    pub validation_contests: Vec<String>,
}

impl AlarmCalibration {
    pub fn validate(&self) -> Result<(), String> {
        if self.schema != ALARM_CALIBRATION_SCHEMA {
            return Err(format!(
                "alarm calibration schema is {:?}; expected {:?}",
                self.schema, ALARM_CALIBRATION_SCHEMA
            ));
        }
        if self.blocks.is_empty() {
            return Err("alarm calibration has no blocks".to_string());
        }
        for (i, block) in self.blocks.iter().enumerate() {
            let finite =
                block.score_lo.is_finite() && block.score_hi.is_finite() && block.value.is_finite();
            if !finite || !(0.0..=1.0).contains(&block.value) {
                return Err(format!(
                    "alarm calibration block {} holds a non-finite or out-of-range number",
                    i + 1
                ));
            }
            if block.score_lo > block.score_hi {
                return Err(format!(
                    "alarm calibration block {} has score_lo above score_hi",
                    i + 1
                ));
            }
            if block.n == 0 || block.k > block.n {
                return Err(format!(
                    "alarm calibration block {} has n {} and k {}; expected 0 <= k <= n, n > 0",
                    i + 1,
                    block.n,
                    block.k
                ));
            }
        }
        for (i, pair) in self.blocks.windows(2).enumerate() {
            if pair[1].score_lo <= pair[0].score_hi {
                return Err(format!(
                    "alarm calibration blocks {} and {} overlap or are out of order",
                    i + 1,
                    i + 2
                ));
            }
            if pair[1].value < pair[0].value {
                return Err(format!(
                    "alarm calibration is not monotone: block {} value {} is below block {} value {}",
                    i + 2,
                    pair[1].value,
                    i + 1,
                    pair[0].value
                ));
            }
        }
        if let Some(threshold) = self.threshold {
            if !self.blocks.iter().any(|b| b.value == threshold) {
                return Err(format!(
                    "alarm threshold {threshold} is not one of the calibration block values"
                ));
            }
        }
        Ok(())
    }

    pub fn calibrate(&self, raw: f64) -> f64 {
        let mut value = self.blocks[0].value;
        for block in &self.blocks {
            if block.score_lo <= raw {
                value = block.value;
            } else {
                break;
            }
        }
        value
    }

    pub fn fires(&self, calibrated: f64) -> bool {
        match self.threshold {
            Some(threshold) => calibrated >= threshold,
            None => false,
        }
    }
}

#[derive(Debug, Clone)]
pub struct Alarm {
    calibration: AlarmCalibration,
}

pub(crate) fn check_size(len: u64, path: &Path) -> Result<(), String> {
    if len > MAX_JSON_BYTES {
        return Err(format!(
            "alarm calibration {} is {}; priorart reads up to {} MiB",
            path.display(),
            crate::dossier::import::mib(len),
            MAX_JSON_BYTES / (1024 * 1024)
        ));
    }
    Ok(())
}

impl Alarm {
    pub(crate) fn from_calibration(calibration: AlarmCalibration) -> Result<Self, String> {
        calibration.validate()?;
        Ok(Self { calibration })
    }

    pub fn load(path: &Path) -> Result<Self, String> {
        let meta = crate::dossier::import::require_regular_file_from(path, "alarm calibration")?;
        check_size(meta.len(), path)?;
        let bytes = std::fs::read(path)
            .map_err(|e| format!("cannot read alarm calibration {}: {e}", path.display()))?;
        let calibration: AlarmCalibration = serde_json::from_slice(&bytes).map_err(|e| {
            format!(
                "{}: not an alarm calibration table: {e}. Write one with eval/dupbench/calibrate_alarm.py.",
                path.display()
            )
        })?;
        Self::from_calibration(calibration).map_err(|e| format!("{}: {e}", path.display()))
    }

    pub fn calibration(&self) -> &AlarmCalibration {
        &self.calibration
    }

    pub fn evaluate(&self, candidates: &[Candidate]) -> AlarmReport {
        let threshold = self.calibration.threshold;
        let status = if threshold.is_some() { "on" } else { "off" };
        let top = candidates
            .first()
            .and_then(|c| c.ranker_score.map(|s| (c, s)));
        match top {
            Some((candidate, raw)) => {
                let calibrated = self.calibration.calibrate(raw);
                let fires = self.calibration.fires(calibrated);
                AlarmReport {
                    schema: ALARM_CALIBRATION_SCHEMA.to_string(),
                    status: status.to_string(),
                    threshold,
                    top_candidate: Some(candidate.prior_id.clone()),
                    top_score: Some(raw),
                    calibrated: Some(calibrated),
                    fires,
                    warning: fires.then(|| ALARM_WARNING.to_string()),
                }
            }
            None => AlarmReport {
                schema: ALARM_CALIBRATION_SCHEMA.to_string(),
                status: status.to_string(),
                threshold,
                top_candidate: None,
                top_score: None,
                calibrated: None,
                fires: false,
                warning: None,
            },
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AlarmReport {
    pub schema: String,
    pub status: String,
    pub threshold: Option<f64>,
    pub top_candidate: Option<String>,
    pub top_score: Option<f64>,
    pub calibrated: Option<f64>,
    pub fires: bool,
    pub warning: Option<String>,
}
