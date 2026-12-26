pub type Error = String;

pub type Result<T> = std::result::Result<T, Error>;

pub const USAGE_EXIT: u8 = 2;

pub const EVIDENCE_EXIT: u8 = 1;
