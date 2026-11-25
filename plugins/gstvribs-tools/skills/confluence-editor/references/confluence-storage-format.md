# Confluence Storage Format Reference

Confluence pages use "storage format" — XHTML with Atlassian-specific macros (`ac:` namespace).

## Common Elements

### Headings
```html
<h1>Heading 1</h1>
<h2>Heading 2</h2>
<h3>Heading 3</h3>
```

### Text formatting
```html
<p>Normal text with <strong>bold</strong>, <em>italic</em>, and <code>inline code</code>.</p>
```

### Links
```html
<!-- External link -->
<a href="https://example.com">Link text</a>

<!-- Internal page link -->
<ac:link><ri:page ri:content-title="Page Title"></ri:page></ac:link>

<!-- Internal page link with custom text -->
<ac:link><ri:page ri:content-title="Page Title"></ri:page><ac:plain-text-link-body><![CDATA[Custom text]]></ac:plain-text-link-body></ac:link>
```

### Lists
```html
<ul>
  <li>Bullet item</li>
  <li>Nested:<ul><li>Sub-item</li></ul></li>
</ul>
<ol>
  <li>Numbered item</li>
</ol>
```

### Tables
```html
<table class="wrapped">
  <tbody>
    <tr>
      <th><p>Header 1</p></th>
      <th><p>Header 2</p></th>
    </tr>
    <tr>
      <td><p>Cell 1</p></td>
      <td><p>Cell 2</p></td>
    </tr>
  </tbody>
</table>
```

## Atlassian Macros

### Code block
```html
<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="UNIQUE-UUID">
  <ac:parameter ac:name="language">bash</ac:parameter>
  <ac:plain-text-body><![CDATA[echo "hello world"]]></ac:plain-text-body>
</ac:structured-macro>
```

Supported languages: `bash`, `python`, `go`, `java`, `javascript`, `json`, `yaml`, `sql`, `xml`, `text`, etc.

### Info/Note/Warning/Tip panels
```html
<!-- Info panel (blue) -->
<ac:structured-macro ac:name="info" ac:schema-version="1"><ac:rich-text-body>
  <p>Info message</p>
</ac:rich-text-body></ac:structured-macro>

<!-- Note panel (yellow) -->
<ac:structured-macro ac:name="note" ac:schema-version="1"><ac:rich-text-body>
  <p>Note message</p>
</ac:rich-text-body></ac:structured-macro>

<!-- Warning panel (red) -->
<ac:structured-macro ac:name="warning" ac:schema-version="1"><ac:rich-text-body>
  <p>Warning message</p>
</ac:rich-text-body></ac:structured-macro>

<!-- Tip panel (green) -->
<ac:structured-macro ac:name="tip" ac:schema-version="1"><ac:rich-text-body>
  <p>Tip message</p>
</ac:rich-text-body></ac:structured-macro>
```

### Table of Contents
```html
<ac:structured-macro ac:name="toc" ac:schema-version="1">
  <ac:parameter ac:name="printable">true</ac:parameter>
  <ac:parameter ac:name="style">disc</ac:parameter>
  <ac:parameter ac:name="maxLevel">3</ac:parameter>
</ac:structured-macro>
```

### Expand (collapsible section)
```html
<ac:structured-macro ac:name="expand" ac:schema-version="1">
  <ac:parameter ac:name="title">Click to expand</ac:parameter>
  <ac:rich-text-body>
    <p>Hidden content here</p>
  </ac:rich-text-body>
</ac:structured-macro>
```

### Two-column layout
```html
<ac:structured-macro ac:name="section" ac:schema-version="1"><ac:rich-text-body>
  <ac:structured-macro ac:name="column" ac:schema-version="1">
    <ac:parameter ac:name="width">50%</ac:parameter>
    <ac:rich-text-body><p>Left column</p></ac:rich-text-body>
  </ac:structured-macro>
  <ac:structured-macro ac:name="column" ac:schema-version="1">
    <ac:parameter ac:name="width">50%</ac:parameter>
    <ac:rich-text-body><p>Right column</p></ac:rich-text-body>
  </ac:structured-macro>
</ac:rich-text-body></ac:structured-macro>
```

### Image attachment
```html
<!-- Basic image -->
<ac:image>
  <ri:attachment ri:filename="screenshot.png"/>
</ac:image>

<!-- Image with width -->
<ac:image ac:width="600">
  <ri:attachment ri:filename="screenshot.png"/>
</ac:image>

<!-- Centered image with width -->
<ac:image ac:align="center" ac:width="800">
  <ri:attachment ri:filename="diagram.png"/>
</ac:image>

<!-- Right-aligned image (useful for thumbnails) -->
<ac:image ac:align="right" ac:width="300">
  <ri:attachment ri:filename="thumbnail.png"/>
</ac:image>
```

Supported `ac:align` values: `left`, `center`, `right`. Width is in pixels.

### Horizontal rule
```html
<hr/>
```

## Ordered Lists with Block Elements

Confluence strips `start=` on `<ol>` tags. If a block element (code macro, panel) sits between two `<ol>` tags, the second list restarts at 1. To avoid this, embed block elements inside `<li>` tags:

```html
<!-- WRONG — numbering restarts after code block -->
<ol>
  <li>Step one</li>
  <li>Paste this:</li>
</ol>
<ac:structured-macro ac:name="code" ac:schema-version="1">
  <ac:plain-text-body><![CDATA[some code]]></ac:plain-text-body>
</ac:structured-macro>
<ol>
  <li>Step three (renders as 1!)</li>
</ol>

<!-- CORRECT — single list, macro inside <li> -->
<ol>
  <li><p>Step one</p></li>
  <li><p>Paste this:</p>
    <ac:structured-macro ac:name="code" ac:schema-version="1">
      <ac:plain-text-body><![CDATA[some code]]></ac:plain-text-body>
    </ac:structured-macro>
  </li>
  <li>Step three (renders as 3)</li>
</ol>
```

The `confluence.py` script auto-fixes this pattern on `update` and `create`.

## Tips

- Confluence may reorder attributes or normalize whitespace on save, so what you wrote is not always what comes back. Always fetch with `get --format storage` to get the canonical format before doing find/replace updates.
- `ac:macro-id` UUIDs are auto-generated. When creating new macros, you can omit them or generate a UUID.
- `CDATA` sections inside `<ac:plain-text-body>` preserve literal content (no HTML escaping needed).
- When doing find/replace, match against the exact storage format from `GET`, not the markdown conversion.
