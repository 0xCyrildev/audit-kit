use serde::{Deserialize, Serialize};
use std::path::Path;

use super::{Candidate, Features, MAX_CANDIDATE_DISTANCE, MAX_JSON_BYTES};

pub const RANKER_WEIGHTS_SCHEMA: &str = "priorart.ranker-weights/v1";

pub const RANKER_ORDERING: [&str; 2] = [
    "ranker score descending (priorart.ranker-weights/v1)",
    "previous candidate order as tie-break",
];

pub const CALL_GRAPH_MISSING: f64 = MAX_CANDIDATE_DISTANCE as f64 + 1.0;

pub const RANKER_FEATURE_NAMES: [&str; 13] = [
    "anchor_function_overlap.shared",
    "anchor_function_overlap.ratio",
    "anchor_state_overlap.shared",
    "anchor_state_overlap.ratio",
    "call_graph_distance",
    "call_graph_distance_missing",
    "mechanism_match.shared_root_causes",
    "mechanism_match.same_contract",
    "impact_match.shared_impacts",
    "identifier_score.specific_symbols",
    "identifier_score.shared_symbols",
    "identifier_score.rarity",
    "identifier_score.ranked",
];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RankerFeature {
    pub name: String,
    #[serde(default)]
    pub kind: Option<String>,
    pub transform: String,
    #[serde(default)]
    pub missing_value: Option<f64>,
    pub mean: f64,
    pub scale: f64,
    pub coefficient: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RankerWeights {
    pub schema: String,
    #[serde(default)]
    pub version: u64,
    #[serde(default)]
    pub seed: u64,
    #[serde(default)]
    pub code_commit: Option<String>,
    pub features: Vec<RankerFeature>,
    pub intercept: f64,
}

impl RankerWeights {
    pub fn validate(&self) -> Result<(), String> {
        if self.schema != RANKER_WEIGHTS_SCHEMA {
            return Err(format!(
                "ranker weights schema is {:?}; expected {:?}",
                self.schema, RANKER_WEIGHTS_SCHEMA
            ));
        }
        if !self.intercept.is_finite() {
            return Err("ranker intercept is not a finite number".to_string());
        }
        let mut seen: Vec<&str> = Vec::new();
        for feature in &self.features {
            if !RANKER_FEATURE_NAMES.contains(&feature.name.as_str()) {
                return Err(format!(
                    "ranker weights name an unknown feature {:?}; known features are {}",
                    feature.name,
                    RANKER_FEATURE_NAMES.join(", ")
                ));
            }
            if seen.contains(&feature.name.as_str()) {
                return Err(format!(
                    "ranker weights list the feature {:?} more than once",
                    feature.name
                ));
            }
            seen.push(feature.name.as_str());
            if feature.transform != "identity" && feature.transform != "log1p" {
                return Err(format!(
                    "ranker feature {:?} has transform {:?}; expected identity or log1p",
                    feature.name, feature.transform
                ));
            }
            if !feature.mean.is_finite() || !feature.coefficient.is_finite() {
                return Err(format!(
                    "ranker feature {:?} has a non-finite mean or coefficient",
                    feature.name
                ));
            }
            if !feature.scale.is_finite() || feature.scale <= 0.0 {
                return Err(format!(
                    "ranker feature {:?} has scale {:?}; expected a finite number > 0",
                    feature.name, feature.scale
                ));
            }
            // The features whose raw value can be null must state the
            // documented substitution; a silent zero is exactly what the
            // missingness rule forbids.
            let nullable =
                feature.name.ends_with(".ratio") || feature.name == "call_graph_distance";
            if nullable {
                match feature.missing_value {
                    Some(value) if value.is_finite() => {}
                    _ => {
                        return Err(format!(
                            "ranker feature {:?} can be null but the table states no finite missing_value; record the documented rule instead of imputing silently",
                            feature.name
                        ))
                    }
                }
            }
        }
        for name in RANKER_FEATURE_NAMES {
            if !seen.contains(&name) {
                return Err(format!(
                    "ranker weights are missing the feature {name:?}; the trained table must carry every feature"
                ));
            }
        }
        Ok(())
    }
}

#[derive(Debug, Clone)]
pub struct Ranker {
    weights: RankerWeights,
}

impl Ranker {
    pub(crate) fn from_weights(weights: RankerWeights) -> Result<Self, String> {
        weights.validate()?;
        Ok(Self { weights })
    }

    pub fn load(path: &Path) -> Result<Self, String> {
        let meta = crate::dossier::import::require_regular_file_from(path, "ranker weights")?;
        if meta.len() > MAX_JSON_BYTES {
            return Err(format!(
                "ranker weights {} are {}; priorart reads up to {} MiB",
                path.display(),
                crate::dossier::import::mib(meta.len()),
                MAX_JSON_BYTES / (1024 * 1024)
            ));
        }
        let bytes = std::fs::read(path)
            .map_err(|e| format!("cannot read ranker weights {}: {e}", path.display()))?;
        let weights: RankerWeights = serde_json::from_slice(&bytes).map_err(|e| {
            format!(
                "{}: not a ranker weights table: {e}. Write one with eval/dupbench/train_ranker.py.",
                path.display()
            )
        })?;
        Self::from_weights(weights).map_err(|e| format!("{}: {e}", path.display()))
    }

    pub fn weights(&self) -> &RankerWeights {
        &self.weights
    }

    pub fn score(&self, candidate: &Candidate) -> f64 {
        let mut z = self.weights.intercept;
        for feature in &self.weights.features {
            let mut value = raw_value(feature, &candidate.features);
            if feature.transform == "log1p" {
                value = value.ln_1p();
            }
            z += feature.coefficient * (value - feature.mean) / feature.scale;
        }
        sigmoid(z)
    }
}

fn raw_value(feature: &RankerFeature, f: &Features) -> f64 {
    let missing = feature.missing_value.unwrap_or(0.0);
    match feature.name.as_str() {
        "anchor_function_overlap.shared" => f.anchor_function_overlap.shared.len() as f64,
        "anchor_function_overlap.ratio" => f.anchor_function_overlap.ratio.unwrap_or(missing),
        "anchor_state_overlap.shared" => f.anchor_state_overlap.shared.len() as f64,
        "anchor_state_overlap.ratio" => f.anchor_state_overlap.ratio.unwrap_or(missing),
        "call_graph_distance" => f
            .call_graph_distance
            .map(f64::from)
            .unwrap_or_else(|| feature.missing_value.unwrap_or(CALL_GRAPH_MISSING)),
        "call_graph_distance_missing" => indicator(f.call_graph_distance.is_none()),
        "mechanism_match.shared_root_causes" => f.mechanism_match.shared_root_causes.len() as f64,
        "mechanism_match.same_contract" => indicator(f.mechanism_match.same_contract),
        "impact_match.shared_impacts" => f.impact_match.shared_impacts.len() as f64,
        "identifier_score.specific_symbols" => f.identifier_score.specific_symbols as f64,
        "identifier_score.shared_symbols" => f.identifier_score.shared_symbols as f64,
        "identifier_score.rarity" => f.identifier_score.rarity as f64,
        "identifier_score.ranked" => indicator(f.identifier_score.ranked),
        // Unreachable after `RankerWeights::validate`; returning a value keeps
        // the function total instead of panicking on a future edit that skips
        // validation.
        _ => 0.0,
    }
}

fn indicator(value: bool) -> f64 {
    if value {
        1.0
    } else {
        0.0
    }
}

fn sigmoid(z: f64) -> f64 {
    let z = z.clamp(-700.0, 700.0);
    1.0 / (1.0 + (-z).exp())
}
