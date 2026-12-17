"""Nobody knows everything: what each layer is told of a sheet."""
from chakra_backend import dhiknow


def sheet(layer, holder, subject="Dhi"):
    return {"layer": layer, "holder_id": holder, "subject": subject, "fields": {f: "x" for f in dhiknow.FIELDS[layer]}}


def test_no_layer_reads_everything():
    ceo = {"id": "c", "layer": "ceo", "subjects": set()}
    dev = {"id": "d", "layer": "implementer", "subjects": {"Dhi"}}
    assert dhiknow.readable(ceo, sheet("implementer", "d")) == ()
    assert "capabilities" not in dhiknow.readable(ceo, sheet("owner", "o"))
    assert "importance" in dhiknow.readable(dev, sheet("owner", "o"))
    assert "capabilities" not in dhiknow.readable(dev, sheet("owner", "o"))
    assert dhiknow.readable(dev, sheet("owner", "o", "Vani")) == ()
    assert "receives" in dhiknow.readable(dev, sheet("implementer", "d"))
