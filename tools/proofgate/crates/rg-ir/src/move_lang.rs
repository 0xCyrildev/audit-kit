use crate::ir::Pos;

#[derive(Debug, Clone)]
pub struct TestFn {
    pub name: String,
    pub pos: Pos,
    pub expected_failure: bool,
    pub signers: Vec<(String, String)>,
    pub params: Vec<String>,
    pub body: String,
    pub calls: Vec<Call>,
}

#[derive(Debug, Clone)]
pub struct Call {
    pub name: String,
    pub path: String,
    pub type_args: String,
    pub args: String,
    pub pos: Pos,
    pub text: String,
}

#[derive(Debug, Clone)]
pub struct File {
    pub module: String,
    pub tests: Vec<TestFn>,
}
