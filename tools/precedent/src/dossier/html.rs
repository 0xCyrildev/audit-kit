use std::path::Path;

pub fn is_html_path(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("html") || e.eq_ignore_ascii_case("htm"))
}

pub fn to_text(html: &str) -> String {
    to_text_with_base(html, None)
}

pub fn to_text_with_base(html: &str, base: Option<&str>) -> String {
    let mut conv = Converter {
        base,
        out: String::with_capacity(html.len()),
        pending_space: false,
        heading: None,
        heading_started: false,
        pre_depth: 0,
        link: None,
        tables: Vec::new(),
        after_close: false,
    };
    conv.convert(html);
    conv.out.replace("\r\n", "\n").replace('\r', "\n")
}

struct LinkOpen {
    href: String,
    start: usize,
}

struct CellBuf {
    text: String,
    header: bool,
    pending_space: bool,
}

struct RowBuf {
    cells: Vec<(String, bool)>,
    header: bool,
}

struct TableBuf {
    rows: Vec<RowBuf>,
    row: Vec<(String, bool)>,
    cell: Option<CellBuf>,
    in_head: bool,
    row_header: bool,
}

struct Converter<'a> {
    base: Option<&'a str>,
    out: String,
    pending_space: bool,
    heading: Option<usize>,
    heading_started: bool,
    pre_depth: usize,
    link: Option<LinkOpen>,
    tables: Vec<TableBuf>,
    after_close: bool,
}

impl Converter<'_> {
    fn convert(&mut self, html: &str) {
        let bytes = html.as_bytes();
        let mut i = 0usize;
        while i < bytes.len() {
            if bytes[i] != b'<' {
                let start = i;
                while i < bytes.len() && bytes[i] != b'<' {
                    i += 1;
                }
                self.push_text(&html[start..i]);
                continue;
            }
            if matches_ci(bytes, i, b"<!--") {
                i = find_from(bytes, i + 4, b"-->").map_or(bytes.len(), |p| p + 3);
                continue;
            }
            if matches_ci(bytes, i, b"<![CDATA[") {
                let start = i + 9;
                let end = find_from(bytes, start, b"]]>").unwrap_or(bytes.len());
                self.push_text(&html[start..end]);
                i = end.saturating_add(3).min(bytes.len());
                continue;
            }
            if bytes.get(i + 1).is_some_and(|c| *c == b'!' || *c == b'?') {
                i = find_from(bytes, i + 2, b">").map_or(bytes.len(), |p| p + 1);
                continue;
            }
            let mut j = i + 1;
            let closing = bytes.get(j) == Some(&b'/');
            if closing {
                j += 1;
            }
            let name_start = j;
            while j < bytes.len() && is_tag_name_byte(bytes[j]) {
                j += 1;
            }
            let name: String = html[name_start..j].to_ascii_lowercase();
            if name.is_empty() {
                self.push_char('<');
                i += 1;
                continue;
            }
            let Some(end) = tag_end(bytes, j) else {
                break;
            };
            let tag = &html[i..end];
            i = end;
            if !closing && (name == "script" || name == "style") {
                i = skip_raw_text(bytes, i, &name);
                self.block_boundary();
                continue;
            }
            if !closing && self.after_close {
                // Two sibling elements with nothing between them, such as
                // `<span>$2,000,000</span><span>Min</span>`, are separate
                // words. Text right after a closing tag (`<b>Loan</b>Book`)
                // still joins, so an identifier split by markup stays whole.
                self.soft_space();
            }
            self.after_close = closing;
            self.on_tag(&name, closing, tag);
        }
        if self.heading.is_some() {
            trim_trailing_space(&mut self.out);
            block_break(&mut self.out, &mut self.pending_space);
        }
    }

    fn on_tag(&mut self, name: &str, closing: bool, tag: &str) {
        match name {
            "table" => {
                if closing {
                    self.close_table();
                } else {
                    if self.heading.is_some() {
                        trim_trailing_space(&mut self.out);
                        block_break(&mut self.out, &mut self.pending_space);
                        self.heading = None;
                        self.heading_started = false;
                    }
                    self.tables.push(TableBuf {
                        rows: Vec::new(),
                        row: Vec::new(),
                        cell: None,
                        in_head: false,
                        row_header: false,
                    });
                }
            }
            "thead" | "tbody" | "tfoot" if !self.tables.is_empty() => {
                if let Some(table) = self.tables.last_mut() {
                    table.in_head = !closing && name == "thead";
                }
            }
            "tr" if !self.tables.is_empty() => {
                // A new row closes the previous one. Real pages often omit
                // </tr>, and an empty close is a no-op.
                self.close_row();
                if !closing {
                    if let Some(table) = self.tables.last_mut() {
                        table.row_header = table.in_head;
                    }
                }
            }
            "td" | "th" if !self.tables.is_empty() => {
                if closing {
                    self.close_cell();
                } else if let Some(table) = self.tables.last_mut() {
                    table.cell = Some(CellBuf {
                        text: String::new(),
                        header: name == "th" || table.in_head,
                        pending_space: false,
                    });
                }
            }
            "a" => {
                if closing {
                    self.close_link();
                } else if let Some(href) = attr_value(tag, "href") {
                    self.link = Some(LinkOpen {
                        href,
                        start: self.sink_len(),
                    });
                }
            }
            "h1" | "h2" | "h3" | "h4" | "h5" | "h6" if self.tables.is_empty() => {
                if closing {
                    if self.heading.is_some() {
                        trim_trailing_space(&mut self.out);
                        block_break(&mut self.out, &mut self.pending_space);
                        self.heading = None;
                        self.heading_started = false;
                    }
                } else if self.heading.is_none() {
                    block_break(&mut self.out, &mut self.pending_space);
                    let level = name.as_bytes()[1] - b'0';
                    for _ in 0..level {
                        self.out.push('#');
                    }
                    self.out.push(' ');
                    self.heading = Some(level as usize);
                    self.heading_started = false;
                }
            }
            "li" => {
                if self.in_cell() {
                    if !closing {
                        self.separate_cell_item();
                    }
                } else if self.heading.is_none() {
                    if closing {
                        block_break(&mut self.out, &mut self.pending_space);
                    } else {
                        block_break(&mut self.out, &mut self.pending_space);
                        self.out.push_str("- ");
                    }
                }
            }
            "pre" if self.tables.is_empty() => {
                if closing {
                    self.pre_depth = self.pre_depth.saturating_sub(1);
                    block_break(&mut self.out, &mut self.pending_space);
                } else {
                    block_break(&mut self.out, &mut self.pending_space);
                    self.pre_depth += 1;
                }
            }
            "br" | "hr" => {
                if self.in_cell() {
                    self.cell_space();
                } else if self.heading.is_none() {
                    block_break(&mut self.out, &mut self.pending_space);
                }
            }
            "p" | "div" | "ul" | "ol" | "dl" | "dt" | "dd" | "section" | "article" | "header"
            | "footer" | "nav" | "main" | "aside" | "blockquote" | "figure" | "figcaption"
            | "option" | "address" | "fieldset" | "form" | "title"
                if self.heading.is_none() || self.in_cell() =>
            {
                self.block_boundary();
            }
            _ => {}
        }
    }

    fn in_cell(&self) -> bool {
        self.tables.last().is_some_and(|t| t.cell.is_some())
    }

    fn block_boundary(&mut self) {
        if self.in_cell() {
            self.cell_space();
        } else if self.tables.is_empty() {
            block_break(&mut self.out, &mut self.pending_space);
        }
    }

    fn cell_space(&mut self) {
        if let Some(table) = self.tables.last_mut() {
            if let Some(cell) = table.cell.as_mut() {
                cell.pending_space = true;
            }
        }
    }

    fn separate_cell_item(&mut self) {
        if let Some(table) = self.tables.last_mut() {
            if let Some(cell) = table.cell.as_mut() {
                let trimmed = cell.text.trim_end();
                if !trimmed.is_empty() && !trimmed.ends_with(';') {
                    cell.text = format!("{trimmed}; ");
                }
                cell.pending_space = false;
            }
        }
    }

    fn close_cell(&mut self) {
        let Some(table) = self.tables.last_mut() else {
            return;
        };
        if let Some(cell) = table.cell.take() {
            let text = cell.text.split_whitespace().collect::<Vec<_>>().join(" ");
            if cell.header {
                table.row_header = true;
            }
            table.row.push((text, cell.header));
        }
    }

    fn close_row(&mut self) {
        self.close_cell();
        let Some(table) = self.tables.last_mut() else {
            return;
        };
        let header = table.row_header && table.row.iter().all(|(_, h)| *h);
        let cells = std::mem::take(&mut table.row);
        if cells.iter().any(|(t, _)| !t.is_empty()) {
            table.rows.push(RowBuf { cells, header });
        }
        table.row_header = table.in_head;
    }

    fn close_table(&mut self) {
        self.close_row();
        let Some(table) = self.tables.pop() else {
            return;
        };
        let rendered = render_table(&table);
        if rendered.is_empty() {
            return;
        }
        if self.in_cell() {
            self.push_text(&rendered.replace('\n', " "));
        } else {
            block_break(&mut self.out, &mut self.pending_space);
            self.out.push_str(&rendered);
            block_break(&mut self.out, &mut self.pending_space);
            // A blank line so the row bullets do not absorb the next paragraph.
            if !self.out.ends_with("\n\n") {
                self.out.push('\n');
            }
        }
    }

    fn sink_len(&self) -> usize {
        if let Some(table) = self.tables.last() {
            if let Some(cell) = &table.cell {
                return cell.text.len();
            }
        }
        self.out.len()
    }

    fn text_since(&self, start: usize) -> String {
        if let Some(table) = self.tables.last() {
            if let Some(cell) = &table.cell {
                return cell.text[floor_char_boundary(&cell.text, start)..].to_string();
            }
        }
        self.out[floor_char_boundary(&self.out, start)..].to_string()
    }

    fn close_link(&mut self) {
        let Some(link) = self.link.take() else {
            return;
        };
        let Some(url) = crate::fetch::url::resolve_link(self.base, &link.href) else {
            return;
        };
        let written = self.text_since(link.start);
        let trimmed = written.trim();
        if trimmed.is_empty() {
            self.push_text(&url);
        } else if trimmed != url && !trimmed.contains(&url) {
            self.push_text(&format!(" {url}"));
        }
    }

    fn push_char(&mut self, c: char) {
        if let Some(table) = self.tables.last_mut() {
            if let Some(cell) = table.cell.as_mut() {
                push_cell_char(cell, c);
                return;
            }
            // Whitespace between cells is not page text.
            return;
        }
        push_char(
            &mut self.out,
            c,
            &mut self.pending_space,
            self.heading,
            &mut self.heading_started,
            self.pre_depth > 0,
        );
    }

    fn soft_space(&mut self) {
        if let Some(table) = self.tables.last_mut() {
            if let Some(cell) = table.cell.as_mut() {
                cell.pending_space = true;
            }
            return;
        }
        self.pending_space = true;
    }

    fn push_text(&mut self, raw: &str) {
        if !raw.is_empty() {
            self.after_close = false;
        }
        let mut rest = raw;
        while let Some(pos) = rest.find('&') {
            for c in rest[..pos].chars() {
                self.push_char(c);
            }
            let tail = &rest[pos..];
            if let Some((c, consumed)) = entity_at(tail) {
                self.push_char(c);
                rest = &tail[consumed..];
            } else {
                self.push_char('&');
                rest = &tail[1..];
            }
        }
        for c in rest.chars() {
            self.push_char(c);
        }
    }
}

fn push_cell_char(cell: &mut CellBuf, c: char) {
    if c.is_control() && c != '\n' && c != '\t' {
        return;
    }
    if c.is_whitespace() {
        cell.pending_space = true;
        return;
    }
    if cell.pending_space && !cell.text.is_empty() && !cell.text.ends_with(' ') {
        cell.text.push(' ');
    }
    cell.pending_space = false;
    cell.text.push(c);
}

fn render_table(table: &TableBuf) -> String {
    let mut header: Option<Vec<String>> = None;
    let mut lines = Vec::new();
    for row in &table.rows {
        let cells: Vec<String> = row.cells.iter().map(|(t, _)| t.clone()).collect();
        let is_header = row.header && header.is_none();
        if is_header {
            header = Some(cells);
            continue;
        }
        if let Some(names) = &header {
            let mut parts = Vec::new();
            for (i, cell) in cells.iter().enumerate() {
                if cell.is_empty() {
                    continue;
                }
                match names.get(i).map(|s| s.as_str()).filter(|s| !s.is_empty()) {
                    Some(name) => parts.push(format!("{name}: {cell}")),
                    None => parts.push(cell.clone()),
                }
            }
            if !parts.is_empty() {
                lines.push(format!("- {}", parts.join("; ")));
            }
        } else {
            let parts: Vec<&str> = cells
                .iter()
                .filter(|s| !s.is_empty())
                .map(String::as_str)
                .collect();
            if !parts.is_empty() {
                lines.push(format!("- {}", parts.join(" | ")));
            }
        }
    }
    lines.join("\n")
}

fn attr_value(tag: &str, want: &str) -> Option<String> {
    let bytes = tag.as_bytes();
    let mut i = 1usize;
    if bytes.get(i) == Some(&b'/') {
        return None;
    }
    while i < bytes.len() && is_tag_name_byte(bytes[i]) {
        i += 1;
    }
    while i < bytes.len() && bytes[i] != b'>' {
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i >= bytes.len() || bytes[i] == b'>' || bytes[i] == b'/' {
            break;
        }
        let start = i;
        while i < bytes.len()
            && (bytes[i].is_ascii_alphanumeric() || matches!(bytes[i], b'-' | b':' | b'_'))
        {
            i += 1;
        }
        if i == start && bytes[i] != b'=' {
            // Not an attribute name (`<a !x>`, `<a "x">`, `<a é>`): skip the
            // whole char. Without this the loop never advanced (fuzz hang in
            // html_normalize).
            i += 1;
            while i < bytes.len() && !tag.is_char_boundary(i) {
                i += 1;
            }
            continue;
        }
        let name = &tag[start..i];
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if bytes.get(i) != Some(&b'=') {
            continue;
        }
        i += 1;
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        let value = if bytes.get(i).is_some_and(|c| *c == b'"' || *c == b'\'') {
            let quote = bytes[i];
            i += 1;
            let start = i;
            while i < bytes.len() && bytes[i] != quote {
                i += 1;
            }
            let v = tag[start..i].to_string();
            if i < bytes.len() {
                i += 1;
            }
            v
        } else {
            let start = i;
            while i < bytes.len() && !bytes[i].is_ascii_whitespace() && bytes[i] != b'>' {
                i += 1;
            }
            tag[start..i].to_string()
        };
        if name.eq_ignore_ascii_case(want) {
            return Some(decode_attr(&value));
        }
    }
    None
}

fn decode_attr(raw: &str) -> String {
    let mut out = String::new();
    let mut rest = raw;
    while let Some(pos) = rest.find('&') {
        out.push_str(&rest[..pos]);
        let tail = &rest[pos..];
        if let Some((c, consumed)) = entity_at(tail) {
            out.push(c);
            rest = &tail[consumed..];
        } else {
            out.push('&');
            rest = &tail[1..];
        }
    }
    out.push_str(rest);
    out
}

fn is_tag_name_byte(c: u8) -> bool {
    c.is_ascii_alphanumeric() || c == b'-' || c == b':' || c == b'_'
}

fn tag_end(bytes: &[u8], mut i: usize) -> Option<usize> {
    let mut quote = 0u8;
    let mut after_equals = false;
    while i < bytes.len() {
        let c = bytes[i];
        if quote != 0 {
            if c == quote {
                quote = 0;
            }
            i += 1;
            continue;
        }
        if c == b'>' {
            return Some(i + 1);
        }
        if c == b'"' || c == b'\'' {
            if after_equals {
                quote = c;
            }
            after_equals = false;
        } else if c == b'=' {
            after_equals = true;
        } else if !c.is_ascii_whitespace() {
            after_equals = false;
        }
        i += 1;
    }
    None
}

fn skip_raw_text(bytes: &[u8], start: usize, name: &str) -> usize {
    let mut i = start;
    while i < bytes.len() {
        if bytes[i] == b'<'
            && bytes.get(i + 1) == Some(&b'/')
            && matches_ci(bytes, i + 2, name.as_bytes())
        {
            let after = i + 2 + name.len();
            let boundary = bytes
                .get(after)
                .is_none_or(|c| c.is_ascii_whitespace() || *c == b'>' || *c == b'/');
            if boundary {
                return tag_end(bytes, after).unwrap_or(bytes.len());
            }
        }
        i += 1;
    }
    bytes.len()
}

fn matches_ci(bytes: &[u8], at: usize, needle: &[u8]) -> bool {
    bytes.len() >= at + needle.len()
        && bytes[at..at + needle.len()]
            .iter()
            .zip(needle)
            .all(|(a, b)| a.eq_ignore_ascii_case(b))
}

fn find_from(bytes: &[u8], from: usize, needle: &[u8]) -> Option<usize> {
    if from > bytes.len() {
        return None;
    }
    bytes[from..]
        .windows(needle.len())
        .position(|w| w == needle)
        .map(|p| from + p)
}

fn block_break(out: &mut String, pending_space: &mut bool) {
    *pending_space = false;
    if !out.is_empty() && !out.ends_with('\n') {
        out.push('\n');
    }
}

fn floor_char_boundary(s: &str, i: usize) -> usize {
    let mut i = i.min(s.len());
    while !s.is_char_boundary(i) {
        i -= 1;
    }
    i
}

fn trim_trailing_space(out: &mut String) {
    while out.ends_with(' ') {
        out.pop();
    }
}

#[allow(clippy::too_many_arguments)]
fn push_char(
    out: &mut String,
    c: char,
    pending_space: &mut bool,
    heading: Option<usize>,
    heading_started: &mut bool,
    pre: bool,
) {
    if c.is_control() && c != '\n' && c != '\t' {
        return;
    }
    if pre {
        *pending_space = false;
        if c == '\n' {
            out.push('\n');
        } else if heading.is_some() {
            push_heading_char(out, c, heading_started);
        } else {
            out.push(c);
        }
        return;
    }
    if c.is_whitespace() {
        *pending_space = true;
        return;
    }
    if heading.is_some() {
        if *heading_started {
            if *pending_space && !out.ends_with(' ') {
                out.push(' ');
            }
            out.push(c);
        } else {
            // Skip the indentation that HTML source puts before heading text.
            out.push(c);
            *heading_started = true;
        }
        *pending_space = false;
        return;
    }
    if *pending_space && !out.is_empty() && !out.ends_with('\n') && !out.ends_with(' ') {
        out.push(' ');
    }
    *pending_space = false;
    out.push(c);
}

fn push_heading_char(out: &mut String, c: char, heading_started: &mut bool) {
    if c.is_whitespace() {
        if *heading_started && !out.ends_with(' ') {
            out.push(' ');
        }
        return;
    }
    out.push(c);
    *heading_started = true;
}

fn entity_at(tail: &str) -> Option<(char, usize)> {
    // The scan is bounded: no reference this build decodes is longer than 32
    // characters, and a page with many bare `&` characters must not make the
    // conversion quadratic.
    let semi = tail
        .char_indices()
        .skip(1)
        .take(33)
        .find(|(_, c)| *c == ';')
        .map(|(at, _)| at)?;
    let body = &tail[1..semi];
    if body.is_empty() || body.len() > 32 {
        return None;
    }
    let decoded = if let Some(number) = body.strip_prefix('#') {
        let (radix, digits) = if let Some(hex) = number
            .strip_prefix('x')
            .or_else(|| number.strip_prefix('X'))
        {
            (16, hex)
        } else {
            (10, number)
        };
        if digits.is_empty() || !digits.chars().all(|c| c.is_digit(radix)) {
            return None;
        }
        let value = u32::from_str_radix(digits, radix).ok()?;
        // A numeric reference to a control character is dropped: it is never
        // page text, and a dossier must not carry a terminal escape.
        char::from_u32(value).map_or(Some(' '), |c| {
            if c.is_control() && c != '\n' && c != '\t' {
                Some(' ')
            } else {
                Some(c)
            }
        })?
    } else {
        named_entity(body)?
    };
    Some((decoded, semi + 1))
}

fn named_entity(name: &str) -> Option<char> {
    const NAMED: [(&str, char); 31] = [
        ("amp", '&'),
        ("lt", '<'),
        ("gt", '>'),
        ("quot", '"'),
        ("apos", '\''),
        ("nbsp", ' '),
        ("ensp", ' '),
        ("emsp", ' '),
        ("thinsp", ' '),
        ("shy", ' '),
        ("ndash", '\u{2013}'),
        ("mdash", '\u{2014}'),
        ("lsquo", '\u{2018}'),
        ("rsquo", '\u{2019}'),
        ("ldquo", '\u{201c}'),
        ("rdquo", '\u{201d}'),
        ("hellip", '\u{2026}'),
        ("bull", '\u{2022}'),
        ("middot", '\u{00b7}'),
        ("copy", '\u{00a9}'),
        ("reg", '\u{00ae}'),
        ("trade", '\u{2122}'),
        ("times", '\u{00d7}'),
        ("plusmn", '\u{00b1}'),
        ("frac12", '\u{00bd}'),
        ("sect", '\u{00a7}'),
        ("deg", '\u{00b0}'),
        ("laquo", '\u{00ab}'),
        ("raquo", '\u{00bb}'),
        ("euro", '\u{20ac}'),
        ("pound", '\u{00a3}'),
    ];
    NAMED.iter().find(|(n, _)| *n == name).map(|(_, c)| *c)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_stray_non_name_byte_in_a_tag_neither_hangs_nor_panics() {
        assert_eq!(
            attr_value("<a !x href=\"u\">", "href").as_deref(),
            Some("u")
        );
        assert_eq!(attr_value("<a \"x\" href=v>", "href").as_deref(), Some("v"));
        assert_eq!(
            attr_value("<a \u{e9}\u{1f600} href='w'>", "href").as_deref(),
            Some("w")
        );
        assert_eq!(attr_value("<a !!!>", "href"), None);
        assert_eq!(attr_value("<a =x href=y>", "href").as_deref(), Some("y"));
    }

    #[test]
    fn a_link_opened_outside_a_table_and_closed_in_a_cell_does_not_panic() {
        // The link start is a byte offset into the page text; the close reads
        // the cell text, where that offset fell inside a multibyte char.
        let _ = to_text(
            "<p>x<a href=https://e.example/x><table><tr><th>\u{e9}\u{e9}</a></th></tr></table>",
        );
        assert_eq!(floor_char_boundary("a\u{e9}b", 2), 1);
        assert_eq!(floor_char_boundary("a\u{e9}b", 99), 4);
        assert_eq!(floor_char_boundary("", 3), 0);
    }

    #[test]
    fn the_fuzz_crash_input_from_ci_run_45978548735_does_not_panic() {
        let raw = include_bytes!(
            "../../fuzz/corpus/html_normalize/regress-link-start-other-sink-ci45978548735"
        );
        let _ = to_text(&String::from_utf8_lossy(raw));
    }

    #[test]
    fn the_fuzz_timeout_input_from_ci_run_45977542883_terminates() {
        // libFuzzer timeout artifact (html_normalize, run 45977542883): the
        // `'` in `<support'href=...>` stalled attr_value forever.
        let raw = include_bytes!(
            "../../fuzz/corpus/html_normalize/regress-attr-no-progress-ci45977542883"
        );
        let out = to_text(&String::from_utf8_lossy(raw));
        assert!(out.contains("Example Program"));
    }

    #[test]
    fn headings_bullets_and_blocks_become_markdown() {
        let html = "<!doctype html><html><head><title>Program</title></head><body>\
<h1>Example Program</h1><h2>Rewards</h2><ul><li>Critical: &amp; 50,000</li>\
<li>High: 10,000</li></ul><div>Assets in scope</div><p>src/Vault.sol<br>\
src/FeeLedger.sol</p></body></html>";
        let text = to_text(html);
        assert!(text.contains("\n# Example Program\n"), "{text}");
        assert!(text.contains("\n## Rewards\n"), "{text}");
        assert!(text.contains("- Critical: & 50,000\n"), "{text}");
        assert!(text.contains("- High: 10,000\n"), "{text}");
        assert!(text.contains("\nsrc/Vault.sol\n"), "{text}");
        assert!(text.contains("\nsrc/FeeLedger.sol\n"), "{text}");
        assert!(!text.contains('<'), "a tag survived: {text}");
    }

    #[test]
    fn script_and_style_contents_are_never_text() {
        let html = "<p>before</p><SCRIPT type=\"text/javascript\">\
var secret = 'not page text';</SCRIPT><style>.x{color:red}</style>\
<p>after</p><script>unterminated()";
        let text = to_text(html);
        assert!(text.contains("before"), "{text}");
        assert!(text.contains("after"), "{text}");
        assert!(!text.contains("secret"), "{text}");
        assert!(!text.contains("color:red"), "{text}");
        assert!(!text.contains("unterminated"), "{text}");
    }

    #[test]
    fn named_and_numeric_entities_are_decoded() {
        let html = "<li>a &amp; b &lt;c&gt; &quot;d&quot; &#39;e&#39; &#x2F;f &hellip;</li>\
<li>unknown &notanentity; stays</li><li>esc &#27;[31m</li>";
        let text = to_text(html);
        assert!(text.contains("a & b <c> \"d\" 'e' /f \u{2026}"), "{text}");
        assert!(text.contains("unknown &notanentity; stays"), "{text}");
        assert!(!text.contains('\u{1b}'), "an escape survived: {text:?}");
    }

    #[test]
    fn inline_tags_do_not_split_an_identifier() {
        let text = to_text("<p>src/<code>Vault</code>.sol and <b>Loan</b>Book</p>");
        assert!(text.contains("src/Vault.sol and LoanBook"), "{text}");
    }

    #[test]
    fn adjacent_sibling_elements_are_separate_words() {
        let text = to_text("<p><span>$2,000,000</span><span>Minimum reward</span></p>");
        assert!(text.contains("$2,000,000 Minimum reward"), "{text}");
        let cell = to_text(
            "<table><tr><td><span>Critical</span></td><td><span>$2,000,000</span><span>Min</span></td></tr></table>",
        );
        assert!(cell.contains("$2,000,000 Min"), "{cell}");
        assert!(!cell.contains("$2,000,000Min"), "{cell}");
        let heading = to_text("<h3><span>Rewards</span><span>by threat level</span></h3>");
        assert!(heading.contains("### Rewards by threat level"), "{heading}");
    }

    #[test]
    fn heading_text_spanning_lines_is_one_heading() {
        let text = to_text("<h2>\n   Out of\n   scope\n</h2><ul><li>x</li></ul>");
        assert_eq!(text.trim(), "## Out of scope\n- x");
    }

    #[test]
    fn attributes_comments_and_doctype_are_not_text() {
        let html = "<!-- hidden comment --><!doctype html>\
<p><a href=\"https://example.invalid/secret\" title=\"tooltip\">link</a></p>";
        let text = to_text(html);
        assert!(text.contains("link"), "{text}");
        // The visible word is not the href, so the URL is appended. The title
        // attribute and the comment are still not text.
        assert!(text.contains("https://example.invalid/secret"), "{text}");
        assert!(!text.contains("tooltip"), "{text}");
        assert!(!text.contains("hidden"), "{text}");
    }

    #[test]
    fn tables_become_one_bullet_per_row() {
        let text = to_text("<table><tr><td>src/A.sol</td><td>src/B.sol</td></tr></table>");
        assert!(text.contains("- src/A.sol | src/B.sol"), "{text}");
    }

    #[test]
    fn a_header_row_names_each_cell() {
        let html = "<table><tr><th>Severity</th><th>Title</th></tr>\
<tr><td>Critical</td><td>Direct theft</td></tr>\
<tr><td></td><td>Skipped empty</td></tr></table>";
        let text = to_text(html);
        assert!(
            text.contains("- Severity: Critical; Title: Direct theft"),
            "{text}"
        );
        assert!(text.contains("- Title: Skipped empty"), "{text}");
        assert!(!text.contains("Severity: ;"), "{text}");
    }

    #[test]
    fn an_empty_anchor_appends_its_url_and_utm_is_stripped() {
        let html = "<table><tr><td><a href=\"https://github.com/acme/vault?utm_source=x\"><span></span></a></td>\
<td>Vault</td></tr></table>";
        let text = to_text(html);
        assert!(text.contains("https://github.com/acme/vault"), "{text}");
        assert!(!text.contains("utm_source"), "{text}");
    }

    #[test]
    fn a_relative_href_stays_relative_without_a_base_and_resolves_with_one() {
        let html = "<a href=\"contracts/Vault.sol\"></a>";
        assert!(
            to_text(html).contains("contracts/Vault.sol"),
            "{}",
            to_text(html)
        );
        let with = to_text_with_base(html, Some("https://example.com/program/scope"));
        assert!(
            with.contains("https://example.com/program/contracts/Vault.sol"),
            "{with}"
        );
    }

    #[test]
    fn link_text_that_differs_from_the_url_keeps_both() {
        let text = to_text("<a href=\"https://example.com/vault\" title=\"hidden\">docs</a>");
        assert!(text.contains("docs"), "{text}");
        assert!(text.contains("https://example.com/vault"), "{text}");
        assert!(!text.contains("hidden"), "{text}");
    }

    #[test]
    fn plain_text_and_empty_input_pass_through() {
        assert_eq!(to_text(""), "");
        // Trailing whitespace is collapsed, because HTML would not render it.
        assert_eq!(to_text("just text\n"), "just text");
        assert!(!to_text("a < b").contains('\u{0}'));
        assert!(to_text("a < b").contains("a < b"), "{}", to_text("a < b"));
    }

    #[test]
    fn an_unterminated_tag_does_not_quote_attributes() {
        let text = to_text("<p>kept</p><a href=\"https://example.invalid/secret\"");
        assert!(text.contains("kept"), "{text}");
        assert!(!text.contains("secret"), "{text}");
    }

    #[test]
    fn a_stray_apostrophe_inside_a_tag_does_not_swallow_the_document() {
        let html = "<p>before</p><p>contact <support's team> for details</p>\
<h2>Out of scope</h2><ul><li>Attack A</li></ul>";
        let text = to_text(html);
        assert!(text.contains("contact"), "{text}");
        assert!(text.contains("for details"), "{text}");
        assert!(text.contains("## Out of scope"), "{text}");
        assert!(text.contains("- Attack A"), "{text}");
    }

    #[test]
    fn an_unquoted_apostrophe_in_an_attribute_ends_at_the_gt() {
        let text = to_text("<a href=/don't>link</a><p>after</p>");
        assert!(text.contains("link"), "{text}");
        assert!(text.contains("after"), "{text}");
        assert!(!text.contains('<'), "{text}");
    }

    #[test]
    fn a_quoted_attribute_may_contain_gt_and_the_other_quote() {
        let text = to_text("<a title=\"a > b 'c'\" href='x > y'>link</a><p>after</p>");
        assert!(text.contains("link"), "{text}");
        assert!(text.contains("after"), "{text}");
        assert!(!text.contains("title"), "{text}");
        // The href is not the link text, so it is appended. "after" still
        // following it is what shows the quoted `>` did not end the tag.
        assert!(text.contains("x > y"), "{text}");
    }

    #[test]
    fn an_unterminated_quoted_attribute_drops_the_remainder() {
        // Documented behavior: the rest of the bytes are attribute state, so
        // they are not page text.
        let text = to_text("<p>kept</p><a title=\"unterminated>lost");
        assert!(text.contains("kept"), "{text}");
        assert!(
            !text.contains("lost"),
            "the remainder after an unterminated quote is attribute state: {text}"
        );
    }

    #[test]
    fn non_ascii_text_is_preserved() {
        let html = "<p>Réserve — trésorerie</p><li>emoji 😀</li>\
<li>e\u{301} combining</li><li>&#233;t&#xE9; and &amp;</li>";
        let text = to_text(html);
        assert!(text.contains("Réserve — trésorerie"), "{text}");
        assert!(text.contains("emoji 😀"), "{text}");
        assert!(text.contains("e\u{301} combining"), "{text}");
        assert!(text.contains("été and &"), "{text}");
    }

    #[test]
    fn a_long_unknown_entity_is_left_as_written() {
        let mut html = String::from("&");
        html.push_str(&"x".repeat(10_000));
        html.push(';');
        let text = to_text(&html);
        assert!(text.starts_with("&xxx"), "{text}");
        assert!(text.ends_with(';'), "{text}");
    }

    #[test]
    fn the_extension_check_is_case_insensitive() {
        assert!(is_html_path(Path::new("scope.html")));
        assert!(is_html_path(Path::new("scope.HTM")));
        assert!(!is_html_path(Path::new("scope.md")));
        assert!(!is_html_path(Path::new("scope")));
    }

    // ---- mutation follow-up (cargo-mutants run 45988528978 on 6cb50d3) ----
    // These pin the byte-level helpers that the page-level tests only reach
    // through whole documents.

    #[test]
    fn attr_value_reads_every_attribute_form() {
        let href = |tag: &str| attr_value(tag, "href");
        assert_eq!(href("<a href=\"x\">").as_deref(), Some("x"));
        assert_eq!(href("<a href='x'>").as_deref(), Some("x"));
        assert_eq!(href("<a href=x>").as_deref(), Some("x"));
        assert_eq!(href("<a  href = \"x\" >").as_deref(), Some("x"));
        assert_eq!(href("<a\nhref=\"x\">").as_deref(), Some("x"));
        assert_eq!(href("<a href=\t\"x\">").as_deref(), Some("x"));
        assert_eq!(href("<a title=\"t\" href=\"h\">").as_deref(), Some("h"));
        assert_eq!(
            href("<a data-href=\"no\" href=\"yes\">").as_deref(),
            Some("yes")
        );
        assert_eq!(href("<A HREF=\"up\">").as_deref(), Some("up"));
        assert_eq!(href("<a href=\"a&amp;b\">").as_deref(), Some("a&b"));
        assert_eq!(href("<a href=\"\">").as_deref(), Some(""));
        assert_eq!(href("<a href=x/y>").as_deref(), Some("x/y"));
        assert_eq!(href("<a x=1 y=2 href=3>").as_deref(), Some("3"));
        assert_eq!(href("<a title='say \"hi\"' href=h>").as_deref(), Some("h"));
        assert_eq!(href("<a x-y:z_1=\"v\" href=h>").as_deref(), Some("h"));
        assert_eq!(
            attr_value("<a x-y:z_1=\"v\">", "x-y:z_1").as_deref(),
            Some("v")
        );
        assert_eq!(href("<a!href=x>").as_deref(), Some("x"));
        // The value of an unterminated tag runs to the end of the tag text.
        assert_eq!(href("<a href=\"x").as_deref(), Some("x"));
        assert_eq!(href("<a href=x").as_deref(), Some("x"));
        // An unquoted value ends at whitespace.
        assert_eq!(
            attr_value("<a title=a href=b>", "title").as_deref(),
            Some("a")
        );
        assert_eq!(href("<a title=a href=b>").as_deref(), Some("b"));
    }

    #[test]
    fn attr_value_finds_nothing_when_there_is_no_such_attribute() {
        let href = |tag: &str| attr_value(tag, "href");
        assert_eq!(href("<a href>"), None);
        assert_eq!(href("</a>"), None);
        assert_eq!(href("<a>"), None);
        assert_eq!(href("<a"), None);
        assert_eq!(href("<"), None);
        assert_eq!(href("<a title=\"t\">"), None);
        assert_eq!(href("<a/href=\"x\">"), None);
        assert_eq!(href("<a title=\"href=x\">"), None);
        // the tag name is not an attribute name, whatever characters it holds
        assert_eq!(href("<href=x>"), None);
        assert_eq!(attr_value("<a-b=1>", "a-b"), None);
        assert_eq!(attr_value("<a:b=1>", "a:b"), None);
        assert_eq!(attr_value("<a_b=1>", "a_b"), None);
    }

    #[test]
    fn tag_end_is_the_index_past_the_closing_gt() {
        assert_eq!(tag_end(b"<a>", 0), Some(3));
        assert_eq!(tag_end(b"<a href=\"x>y\">z", 0), Some(14));
        assert_eq!(tag_end(b"<a href='x\"'>", 0), Some(13));
        assert_eq!(tag_end(b"<a href = 'x>y'>", 0), Some(16));
        // a stray quote that does not follow `=` is not an attribute quote
        assert_eq!(tag_end(b"<a b'c>", 0), Some(7));
        assert_eq!(tag_end(b"<a href=x 'y>y'>", 0), Some(13));
        assert_eq!(tag_end(b"xx>yy>", 3), Some(6));
        assert_eq!(tag_end(b"<a href=\"x>", 0), None);
        assert_eq!(tag_end(b"abc", 3), None);
        assert_eq!(tag_end(b"abc", 0), None);
    }

    #[test]
    fn skip_raw_text_stops_after_the_matching_close_tag_only() {
        assert_eq!(skip_raw_text(b"var a=1;</script>rest", 0, "script"), 17);
        assert_eq!(skip_raw_text(b"x</SCRIPT >y", 0, "script"), 11);
        assert_eq!(skip_raw_text(b"a</scripts>b</script>", 0, "script"), 21);
        assert_eq!(skip_raw_text(b"</script/>", 0, "script"), 10);
        assert_eq!(skip_raw_text(b"abc", 0, "script"), 3);
        assert_eq!(skip_raw_text(b"a</style>b", 0, "script"), 10);
        assert_eq!(skip_raw_text(b"<</script>", 0, "script"), 10);
    }

    #[test]
    fn find_from_and_matches_ci_are_exact_at_their_edges() {
        assert_eq!(find_from(b"abcabc", 0, b"bc"), Some(1));
        assert_eq!(find_from(b"abcabc", 2, b"bc"), Some(4));
        assert_eq!(find_from(b"abc", 2, b"c"), Some(2));
        assert_eq!(find_from(b"abc", 3, b"c"), None);
        assert_eq!(find_from(b"abc", 4, b"c"), None);
        assert_eq!(find_from(b"abc", 0, b"x"), None);
        assert!(matches_ci(b"ABC", 0, b"abc"));
        assert!(matches_ci(b"xABC", 1, b"abc"));
        assert!(matches_ci(b"xAB", 1, b"ab"));
        assert!(!matches_ci(b"AB", 0, b"abc"));
        assert!(!matches_ci(b"xAB", 1, b"abc"));
        assert!(!matches_ci(b"ABD", 0, b"abc"));
    }

    #[test]
    fn character_references_decode_exactly() {
        assert_eq!(entity_at("&amp;x"), Some(('&', 5)));
        assert_eq!(entity_at("&#65;"), Some(('A', 5)));
        assert_eq!(entity_at("&#x41;"), Some(('A', 6)));
        assert_eq!(entity_at("&#X41;"), Some(('A', 6)));
        assert_eq!(entity_at("&#9;"), Some(('\t', 4)));
        assert_eq!(entity_at("&#10;"), Some(('\n', 5)));
        // control characters and invalid scalar values become a space
        assert_eq!(entity_at("&#0;"), Some((' ', 4)));
        assert_eq!(entity_at("&#27;"), Some((' ', 5)));
        assert_eq!(entity_at("&#xD800;"), Some((' ', 8)));
        assert_eq!(entity_at("&#x110000;"), Some((' ', 10)));
        assert_eq!(entity_at("&#x;"), None);
        assert_eq!(entity_at("&#12a;"), None);
        assert_eq!(entity_at("&#99999999999;"), None);
        assert_eq!(entity_at("&;"), None);
        assert_eq!(entity_at("&nosuch;"), None);
        assert_eq!(entity_at("&amp"), None);
        // the longest body this build accepts is 32 bytes
        let at_cap = format!("&#{}0;", "0".repeat(30));
        assert_eq!(entity_at(&at_cap), Some((' ', 34)));
        let over = format!("&#{}0;", "0".repeat(31));
        assert_eq!(entity_at(&over), None);
        // a multibyte character before the `;` does not break the scan
        assert_eq!(entity_at("&\u{e9};"), None);
    }

    #[test]
    fn small_text_helpers_do_exactly_one_thing() {
        let mut out = String::from("ab  ");
        trim_trailing_space(&mut out);
        assert_eq!(out, "ab");
        let mut out = String::from("  ");
        trim_trailing_space(&mut out);
        assert_eq!(out, "");
        let mut out = String::from("a");
        trim_trailing_space(&mut out);
        assert_eq!(out, "a");

        assert_eq!(floor_char_boundary("a\u{e9}", 2), 1);
        assert_eq!(floor_char_boundary("a\u{e9}", 3), 3);
        assert_eq!(floor_char_boundary("a\u{e9}", 99), 3);
        assert_eq!(floor_char_boundary("abc", 1), 1);
        assert_eq!(floor_char_boundary("\u{e9}", 1), 0);

        let mut pending = true;
        let mut out = String::new();
        block_break(&mut out, &mut pending);
        assert_eq!((out.as_str(), pending), ("", false));
        let mut out = String::from("a");
        block_break(&mut out, &mut pending);
        assert_eq!(out, "a\n");
        block_break(&mut out, &mut pending);
        assert_eq!(out, "a\n");

        let mut started = false;
        let mut out = String::new();
        push_heading_char(&mut out, ' ', &mut started);
        assert_eq!((out.as_str(), started), ("", false));
        push_heading_char(&mut out, 'a', &mut started);
        assert_eq!((out.as_str(), started), ("a", true));
        push_heading_char(&mut out, ' ', &mut started);
        push_heading_char(&mut out, '\t', &mut started);
        assert_eq!(out, "a ");
        push_heading_char(&mut out, 'b', &mut started);
        assert_eq!(out, "a b");
    }

    #[test]
    fn attr_value_survives_a_tag_cut_off_mid_attribute() {
        // to_text only passes complete tags, but attr_value must not read past
        // the end of whatever it is given.
        assert_eq!(attr_value("<a   ", "href"), None);
        assert_eq!(attr_value("<a href", "href"), None);
        assert_eq!(attr_value("<a href   ", "href"), None);
        assert_eq!(attr_value("<a href=   ", "href").as_deref(), Some(""));
        assert_eq!(attr_value("<a href=x ", "href").as_deref(), Some("x"));
        assert_eq!(attr_value("<a title=x  ", "href"), None);
        assert_eq!(
            attr_value("<a href=\"open", "href").as_deref(),
            Some("open")
        );
    }

    #[test]
    fn a_quoted_value_that_ends_in_an_equals_sign_keeps_the_next_attribute() {
        assert_eq!(
            attr_value("<a title=\"q=\" href=\"u\">", "href").as_deref(),
            Some("u")
        );
    }
}
