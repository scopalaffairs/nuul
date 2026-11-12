from scripts.import_chatgpt_folder import build_asset_map

HEX_A = "file_00000000d2b07246b0a9bba7ea0a6c9c"
HEX_B = "file_000000009b607246ac566a4a53d6a692"


def test_asset_map_matches_every_export_filename_shape(tmp_path):
    for name in (
        f"{HEX_A}-IMG_1662.jpeg",
        f"21df57508ff7395#{HEX_B}#p_2.jpg-p_2.jpg",
        "file-ABwd52s1ZQLrAXoLMYd358sV-photo.png",
        "notes-about-file_handling.txt",
    ):
        (tmp_path / name).write_bytes(b"x")

    asset_map = build_asset_map(tmp_path)

    assert asset_map[f"sediment://{HEX_A}"].name == f"{HEX_A}-IMG_1662.jpeg"
    assert asset_map[f"sediment://{HEX_B}"].name.endswith("p_2.jpg")
    assert asset_map["file-service://file-ABwd52s1ZQLrAXoLMYd358sV"].name.endswith("photo.png")
    assert len(asset_map) == 3
