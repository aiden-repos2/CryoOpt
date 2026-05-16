from xml.dom.minidom import parseString

from cryoopt.visualization.svg_clip_ids import normalize_svg_clip_ids

SVG_NAMESPACE = "http://www.w3.org/2000/svg"


def test_different_raw_clip_ids_preserve_geometry_metadata_and_user_text() -> None:
    template = b'''<svg xmlns="http://www.w3.org/2000/svg">
<metadata>clip-path="url(#first)" id="first" &amp; measured</metadata>
<text>url(#first) is user text</text>
<defs><clipPath id="CLIP"><rect x="0.00000000000001"
height="1.234567890123456"/></clipPath></defs>
<path clip-path="url(#CLIP)" d="M 1.234567890123456 2"/>
</svg>'''
    first = template.replace(b"CLIP", b"first")
    second = template.replace(b"CLIP", b"second")

    normalized = normalize_svg_clip_ids(first)

    assert first != second
    assert normalized == normalize_svg_clip_ids(second)
    assert normalized == normalize_svg_clip_ids(normalized)
    assert b'x="0.00000000000001"' in normalized
    assert b'height="1.234567890123456"' in normalized
    assert b'd="M 1.234567890123456 2"' in normalized
    with parseString(first) as original, parseString(normalized) as result:
        for tag in ("metadata", "text"):
            assert result.getElementsByTagName(tag)[0].toxml() == (
                original.getElementsByTagName(tag)[0].toxml()
            )


def test_multiple_clips_and_references_keep_their_original_targets() -> None:
    source = b'''<svg xmlns="http://www.w3.org/2000/svg">
<defs><clipPath id="second"><rect width="2"/></clipPath>
<clipPath id="first"><rect width="1"/></clipPath></defs>
<path clip-path="url(#first)"/><path clip-path="url(#second)"/>
<path clip-path="url(#first)"/>
</svg>'''

    with parseString(normalize_svg_clip_ids(source)) as document:
        clips = document.getElementsByTagNameNS(SVG_NAMESPACE, "clipPath")
        assert tuple(clip.getAttribute("id") for clip in clips) == (
            "cryoopt-clip-0", "cryoopt-clip-1",
        )
        assert tuple(
            clip.getElementsByTagName("rect")[0].getAttribute("width")
            for clip in clips
        ) == ("2", "1")
        assert tuple(
            path.getAttribute("clip-path")
            for path in document.getElementsByTagName("path")
        ) == (
            "url(#cryoopt-clip-1)",
            "url(#cryoopt-clip-0)",
            "url(#cryoopt-clip-1)",
        )


def test_non_clip_ids_and_foreign_namespace_attributes_remain_unchanged() -> None:
    source = b'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:other="urn:test">
<path id="cryoopt-clip-0"/><other:item id="cryoopt-clip-1"
clip-path="url(#raw)"/><other:clipPath id="foreign"/>
<defs><clipPath id="raw"><rect width="2"/></clipPath></defs>
<path clip-path="url(#raw)"/><path clip-path="url(#unrelated)"/>
</svg>'''

    normalized = normalize_svg_clip_ids(source)

    assert normalized == normalize_svg_clip_ids(normalized)
    with parseString(normalized) as document:
        (clip,) = document.getElementsByTagNameNS(SVG_NAMESPACE, "clipPath")
        assert clip.getAttribute("id") == "cryoopt-clip-2"
        (foreign,) = document.getElementsByTagNameNS("urn:test", "item")
        assert foreign.getAttribute("id") == "cryoopt-clip-1"
        assert foreign.getAttribute("clip-path") == "url(#raw)"
        (foreign_clip,) = document.getElementsByTagNameNS("urn:test", "clipPath")
        assert foreign_clip.getAttribute("id") == "foreign"
        paths = document.getElementsByTagName("path")
        assert paths[0].getAttribute("id") == "cryoopt-clip-0"
        assert paths[1].getAttribute("clip-path") == "url(#cryoopt-clip-2)"
        assert paths[2].getAttribute("clip-path") == "url(#unrelated)"
