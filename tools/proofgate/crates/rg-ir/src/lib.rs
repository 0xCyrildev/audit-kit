#![forbid(unsafe_code)]

pub mod finding;
pub mod ir;
pub mod move_lang;
pub mod solana;

pub use finding::{Finding, Severity, Suppression};

pub fn words(name: &str) -> Vec<String> {
    let mut out = Vec::new();
    for part in name.split(|c: char| !c.is_ascii_alphanumeric()) {
        let chars: Vec<char> = part.chars().collect();
        let mut start = 0;
        for i in 1..chars.len() {
            let (prev, cur) = (chars[i - 1], chars[i]);
            let next_lower = chars.get(i + 1).is_some_and(|c| c.is_ascii_lowercase());
            let boundary = (prev.is_ascii_lowercase() && cur.is_ascii_uppercase())
                || (prev.is_ascii_uppercase() && cur.is_ascii_uppercase() && next_lower)
                || (prev.is_ascii_digit() && cur.is_ascii_alphabetic());
            if boundary {
                out.push(chars[start..i].iter().collect::<String>());
                start = i;
            }
        }
        if start < chars.len() {
            out.push(chars[start..].iter().collect::<String>());
        }
    }
    out.into_iter()
        .map(|w| {
            w.to_ascii_lowercase()
                .trim_end_matches(|c: char| c.is_ascii_digit())
                .to_string()
        })
        .filter(|w| !w.is_empty())
        .collect()
}

pub fn snippet(text: &str, max: usize) -> String {
    let one_line = text.split_whitespace().collect::<Vec<_>>().join(" ");
    if one_line.chars().count() <= max {
        one_line
    } else {
        let cut: String = one_line.chars().take(max.saturating_sub(1)).collect();
        format!("{cut}…")
    }
}

#[cfg(test)]
mod tests {
    use super::{snippet, words};

    #[test]
    fn snippets_are_single_line_and_bounded() {
        assert_eq!(snippet("a(\n   b,\n   c)", 80), "a( b, c)");
        assert_eq!(snippet("abcdef", 4), "abc…");
    }

    fn split(name: &str) -> String {
        words(name).join(" ")
    }

    #[test]
    fn words_splits_camel_case() {
        assert_eq!(split("getRoleMember"), "get role member");
        assert_eq!(split("isSecureNow"), "is secure now");
        // One-character parts exercise the neighbouring-character lookups.
        assert_eq!(split("aB"), "a b");
        assert_eq!(split("a1"), "a");
        assert_eq!(split("1a"), "a");
    }

    #[test]
    fn words_splits_acronyms_before_a_capitalised_word() {
        assert_eq!(split("USDCWhale"), "usdc whale");
        assert_eq!(split("getURLValue"), "get url value");
        assert_eq!(split("ABCDef"), "abc def");
        // A trailing acronym with no word after it is one word.
        assert_eq!(split("fetchAPI"), "fetch api");
        assert_eq!(split("URL"), "url");
    }

    #[test]
    fn words_splits_digits_and_drops_them_from_the_end() {
        assert_eq!(split("user1"), "user");
        assert_eq!(split("a1b"), "a b");
        assert_eq!(split("x9y9"), "x y");
        assert_eq!(split("v2Pool"), "v pool");
    }

    #[test]
    fn words_splits_separators_and_screaming_case() {
        assert_eq!(split("ADMIN_ROLE"), "admin role");
        assert_eq!(split("snake_case_name"), "snake case name");
        assert_eq!(split("kebab-case"), "kebab case");
        assert_eq!(split("a::b.c/d"), "a b c d");
    }

    #[test]
    fn words_of_nothing_or_only_separators_is_empty() {
        assert_eq!(words(""), Vec::<String>::new());
        assert_eq!(words("___"), Vec::<String>::new());
        assert_eq!(words("123"), Vec::<String>::new());
        // A single character is still a word.
        assert_eq!(words("A"), vec!["a".to_string()]);
    }
}
