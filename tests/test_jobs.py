from splatty.jobs import MAX_ARGS_LENGTH, encode_args


def test_encodes_args_as_json():
    assert encode_args([1, "two", {"three": 3}]) == '[1, "two", {"three": 3}]'


def test_none_stays_none():
    assert encode_args(None) is None


def test_truncates_long_args():
    encoded = encode_args(["x" * 5000])
    assert encoded.endswith("...(truncated)")
    assert len(encoded) == MAX_ARGS_LENGTH + len("...(truncated)")


def test_unserializable_args_return_none():
    assert encode_args({1, 2, 3}) is None
