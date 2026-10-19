from pytestqt.qtbot import QtBot
from tests.unit._counted_fixture import source_document

from cryoopt.gui.editors.object_form import ObjectForm
from cryoopt.gui.editors.schema import ProjectSchema


def test_counted_source_choice_exposes_required_power_and_count(qtbot: QtBot) -> None:
    schema = ProjectSchema()
    source_schema = schema.root["$defs"]["SystemDefinition"]["properties"][
        "heat_sources"
    ]["items"]
    choices = schema.choices(source_schema)
    choice = next(item for item in choices if item.tag == ("kind", "counted_empirical"))
    assert choice.label == "counted empirical"
    assert {"count", "power_per_line"}.issubset(choice.schema["required"])
    assert "default" not in choice.schema["properties"]["count"]
    schema.root = {"$defs": schema.root["$defs"], **choice.schema}
    form = ObjectForm(schema, source_document(), ())
    qtbot.addWidget(form)
    for field in (
        "power_per_line",
        "count",
        "receiving_stage_id",
        "validity_conditions",
    ):
        assert (field,) in form.fields
        assert form.fields[(field,)].accessibleName()
