use crate::ir::{Expr, Pos, Stmt};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Dialect {
    #[default]
    Rust,
    TypeScript,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Prior {
    pub function: usize,
    pub setup: bool,
}

#[derive(Debug, Clone, PartialEq, Default)]
pub struct Function {
    pub name: String,
    pub owner: Option<String>,
    pub method: bool,
    pub module: String,
    pub test: bool,
    pub hook: bool,
    pub should_panic: bool,
    pub synthetic: bool,
    pub params: Vec<String>,
    pub required: usize,
    pub variadic: bool,
    pub before: Vec<Prior>,
    pub header: String,
    pub body: Vec<Stmt>,
    pub pos: Pos,
}

impl Function {
    pub fn accepts(&self, nargs: usize) -> bool {
        nargs >= self.required && (self.variadic || nargs <= self.params.len())
    }
}

#[derive(Debug, Clone, Default, PartialEq)]
pub struct File {
    pub dialect: Dialect,
    pub functions: Vec<Function>,
    pub consts: Vec<(String, Expr)>,
}

#[cfg(test)]
mod tests {
    use super::Function;

    fn f(required: usize, params: usize, variadic: bool) -> Function {
        Function {
            required,
            params: (0..params).map(|i| format!("p{i}")).collect(),
            variadic,
            ..Function::default()
        }
    }

    #[test]
    fn accepts_only_a_call_that_can_supply_every_required_parameter() {
        let g = f(2, 3, false);
        assert!(!g.accepts(1), "fewer than required");
        assert!(g.accepts(2), "exactly required");
        assert!(g.accepts(3), "every parameter");
        assert!(!g.accepts(4), "more than every parameter");
    }

    #[test]
    fn a_variadic_function_accepts_more_arguments() {
        let g = f(2, 3, true);
        assert!(!g.accepts(1));
        assert!(g.accepts(2));
        assert!(g.accepts(3));
        assert!(g.accepts(9), "a rest parameter takes the rest");
    }

    #[test]
    fn a_zero_parameter_function_accepts_only_zero_or_more_when_variadic() {
        let g = f(0, 0, false);
        assert!(g.accepts(0));
        assert!(!g.accepts(1));
        let v = f(0, 0, true);
        assert!(v.accepts(0));
        assert!(v.accepts(5));
    }
}
