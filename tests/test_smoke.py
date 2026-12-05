"""冒烟测试：保证包能导入、版本号存在。"""
import first_light


def test_version():
    assert first_light.__version__.startswith("0.1")


def test_import_pipeline_modules():
    import first_light.parser     # noqa: F401
    import first_light.pinmap     # noqa: F401
    import first_light.codegen    # noqa: F401
    import first_light.agent      # noqa: F401
