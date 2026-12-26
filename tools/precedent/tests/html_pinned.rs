use priorart::dossier::html::to_text;

const CASES: &[(&str, &str)] = &[
    (
        "<table><thead><tr><th>Sev</th><th>Pay</th></tr></thead><tbody><tr><td>High</td><td>10 &amp; up</td><tr><td>Low</td><td>1</td></tbody></table>",
        "- Sev: High; Pay: 10 & up\n- Sev: Low; Pay: 1\n\n",
    ),
    (
        "<table><tr><td><ul><li>one</li><li>two</li></ul></td><td>a<br>b<hr>c</td></tr></table>",
        "- one; two | a b c\n\n",
    ),
    (
        "<table><tr><td>outer<table><tr><td>inner</td></tr></table>tail</td></tr></table><p>after</p>",
        "- outer- innertail\n\nafter\n",
    ),
    (
        "<p>See <a href=\"https://x.test/a\">the doc</a> and <a href='/rel'>rel</a>.</p><table><tr><td><a href=https://y.test>cell link</a></td></tr></table>",
        "See the doc https://x.test/a and rel /rel.\n- cell link https://y.test\n\n",
    ),
    (
        "<h2>Title <b>bold</b></h2><table><tr><td><h3>in cell</h3></td></tr></table><h1>Next</h1>",
        "## Title bold\n- in cell\n\n# Next\n",
    ),
    (
        "<pre>code  line\n  two</pre><pre><pre>nested</pre>still</pre>text",
        "code  line\n  two\nnested\nstill\ntext",
    ),
    (
        "<p>&lt;tag&gt; &#65;&#x42;&#X43; &zz; &amp &#; &#x; &nbsp;x</p>",
        "<tag> ABC &zz; &amp &#; &#x; x\n",
    ),
    (
        "<a  class = \"c\"   href = \" spaced \" >s</a><a title=\"t\"href=z>t</a><a/ href=q>u</a><a href=\"unterminated>v",
        "s spacedt zu",
    ),
    (
        "<A HREF=\"up\">Up</A><div>d1<div>d2</div></div><ol><li>x<li>y</ol>",
        "Up up\nd1\nd2\n- x\n- y\n",
    ),
    (
        "<script>var a = \"<p>no</p>\";</script><style>p{}</style><p>yes</p><textarea>raw <b>t</b></textarea>",
        "yes\nraw t",
    ),
    (
        "<table><tr><th>H</th></tr><tr><td>  spaced   cell  </td><td></td></tr></table>",
        "- H: spaced cell\n\n",
    ),
    (
        "<table><tr><td>a</td></tr></table><table><tr><td>b</td></tr>",
        "- a\n\n",
    ),
    (
        "text<br>line<hr>rule<li>loose</li><td>stray cell</td><tr>stray row",
        "text\nline\nrule\n- loose\nstray cell stray row",
    ),
    (
        "<p>tail &amp;</p><a href=\"&amp;q=1&#38;r=2\">e</a><a href=x y=z>w</a>",
        "tail &\ne &q=1&r=2w x",
    ),
    (
        "<div>café über <b>中文</b></div><a é href=h>i</a><a !x href=k>j</a><a \"x\" href=m>n</a>",
        "café über 中文\ni hj kn m",
    ),
    (
        "<p>a</p   ><p >b</p><p\n>c</p><br/><p/>d<!-- comment <p> --><p>e</p><!doctype x>",
        "a\nb\nc\nd\ne\n",
    ),
    (
        "<table><caption>cap</caption><tr><td><p>p1</p><p>p2</p></td><td><div>d</div></td></tr></table>",
        "- p1 p2 | d\n\n",
    ),
    (
        "<table><tr><td>x<a href=\"h\">link in cell</a> y</td><th>th<br/>line</th></tr><tfoot><tr><td>f</td></tr></tfoot></table>",
        "- xlink in cell h y | th line\n- f\n\n",
    ),
    (
        "<h4>Head<br>break</h4><h5><li>li in head</li></h5><h6>end",
        "#### Headbreak\n##### li in head\n###### end\n",
    ),
    (
        "<a href=\"u1\">one <a href=\"u2\">two</a></a><a href=\"\">empty</a><a>nohref</a>",
        "one two u2 empty nohref",
    ),
    (
        "a<![CDATA[x < y]]>b",
        "ax < yb",
    ),
    (
        "text<abc",
        "text",
    ),
    (
        "<table><thead><tr><td>H1</td><td>H2</td></tr></thead><tbody><tr><td>v1</td><td>v2</td></tr></tbody></table>",
        "- H1: v1; H2: v2\n\n",
    ),
    (
        "x<table><tr><td><pre>a  b</td></tr></table>c   d",
        "x\n- a b\n\nc d",
    ),
    (
        "<h2>a<p>b</p>c</h2>",
        "## abc\n",
    ),
    (
        "see<a href=\"https://z.test/e\"></a> and <a href=\"https://u.test/\">see https://u.test/</a>",
        "seehttps://z.test/e and see https://u.test/",
    ),
    (
        "<table><tr><td>a\nb\tc\u{0001}d</td></tr></table>",
        "- a b cd\n\n",
    ),
    (
        "a<p:x>b<p_y>c<p-z>d",
        "abcd",
    ),
    (
        "a\tb\u{0001}c &#+65; &#x+41;",
        "a bc &#+65; &#x+41;",
    ),
];

#[test]
fn html_conversions_are_pinned() {
    for (k, (html, want)) in CASES.iter().enumerate() {
        assert_eq!(to_text(html), *want, "case {k}: {html:?}");
    }
}
