"""EGX Data Center: official-source statements, validation, storage and model adapter.

Core modules (schema, validate, service, stores, adapter_to_model) do not import Streamlit.
The two public UI entry points are loaded lazily.
"""


def __getattr__(name):
    if name in ("official_frames", "render_data_center"):
        from . import ui
        return getattr(ui, name)
    raise AttributeError(name)
