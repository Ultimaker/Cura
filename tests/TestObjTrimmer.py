from scripts.obj_trimmer import process_obj


def test_trim_untextured_faces(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "platform.obj"
    result = tmp_path / "trimmed.obj"
    source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\n\n"
                      "vn 0 0 1\nf 1 2 3\nf 3//1 2//1 1//1\n")

    process_obj(str(source), str(result))

    assert result.read_text().splitlines() == [
        "v 0.0 0.0 0.0", "v 1.0 0.0 0.0", "v 0.0 1.0 0.0",
        "f 1 2 3", "f 3 2 1"
    ]


def test_trim_texture_indices_in_place(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "platform.obj"
    unrelated = tmp_path / "temp"
    unrelated.write_text("keep")
    source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\n"
                      "vt 0 0\nvt 0.0 0.0\nvt 1 0\nvn 0 0 1\n"
                      "f 1/1 2/2 3/3\nf 3/3/1 2/2/1 1/1/1\n")

    process_obj(str(source), str(source))

    assert source.read_text().splitlines()[3:] == [
        "vt 0.0 0.0", "vt 1.0 0.0", "f 1/1 2/1 3/2", "f 3/2 2/1 1/1"
    ]
    assert unrelated.read_text() == "keep"
