"""The report Markdown converter: structure, escaping and link safety."""

from porphyry_geomodel.infrastructure.site.markdown import inline, render, slugify


def test_headings_get_anchor_ids_and_can_be_shifted() -> None:
    assert render("## 3. Model & data") == '<h2 id="3-model-data">3. Model &amp; data</h2>'
    assert render("# Title", heading_offset=1).startswith("<h2")
    assert slugify("Résumé !!") == "r-sum"


def test_paragraph_lines_are_joined_and_inline_rules_apply() -> None:
    html = render("A **bold** word,\nan *italic* one and `code <x>`.")
    assert (
        html
        == "<p>A <strong>bold</strong> word, an <em>italic</em> one and <code>code &lt;x&gt;</code>.</p>"
    )


def test_tables_keep_alignment_and_escape_cells() -> None:
    md = "| Domain | Cu % |\n|---|---:|\n| POR_HYP | <0.3 |\n"
    html = render(md)
    assert '<th style="text-align:left">Domain</th>' in html
    assert '<td style="text-align:right">&lt;0.3</td>' in html
    assert html.count("<tr>") == 2


def test_lists_with_continuation_lines() -> None:
    html = render("- one\n  continued\n- two\n\n1. first\n2. second")
    assert "<ul><li>one continued</li><li>two</li></ul>" in html
    assert "<ol><li>first</li><li>second</li></ol>" in html


def test_fenced_code_is_escaped_and_not_interpreted() -> None:
    html = render("```mermaid\nA --> B\n**not bold**\n```")
    assert html == '<pre><code class="language-mermaid">A --&gt; B\n**not bold**</code></pre>'


def test_html_in_the_source_is_neutralised_and_unsafe_links_are_dropped() -> None:
    assert "<script>" not in render("<script>alert(1)</script>")
    assert 'href="#"' in inline("[x](javascript:alert(1))")
    assert 'href="https://a.example/b"' in inline("[x](https://a.example/b)")


def test_images_and_links_go_through_the_rewrite_hook() -> None:
    html = inline("![fig](figures/a.png) [doc](methodology.md)", lambda u: "assets/" + u)
    assert 'src="assets/figures/a.png"' in html
    assert 'href="assets/methodology.md"' in html


def test_blockquote_and_rule() -> None:
    html = render("> quoted *text*\n\n---\n")
    assert "<blockquote><p>quoted <em>text</em></p></blockquote>" in html
    assert "<hr>" in html
