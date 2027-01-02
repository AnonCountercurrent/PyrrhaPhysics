import csv
from pathlib import Path
import tempfile
import unittest
from math import sqrt

import friction_records as f


def reading(**fields):
    base = dict.fromkeys(f.READINGS,"")
    base.update(id="t1",source="test",material="sample",swatch="piece",opponent="plate",face="front",
                opposingFace="upper",direction="warp",opposingDirection="isotropic",condition="test",
                split="train",role="reference",method="flat-onset",repeat="1",normalN="2",angleDeg="45",
                criterion="test-only")
    return dict(base, **fields)


def binding(**fields):
    base = dict.fromkeys(f.BINDINGS,"")
    base.update(id="b1",source="test",scene="demo",clothId="a",colliderId="b",operation="override",
                value="0",scope="formula test",readings="t1|t2",model="fixture",frictionMmS="5",
                newtonMmS=".25",stepS=".001",fitAction="move",error="1",errorUnit="mm")
    return dict(base,**fields)


def sources(kind="synthetic"):
    return {"test":dict(id="test",kind=kind,reference="test",permission="unit test",originalUnits="SI")}


class FrictionTests(unittest.TestCase):
    def test_protocols(self):
        self.assertAlmostEqual(f.coefficient(reading()),1.)
        self.assertAlmostEqual(f.coefficient(reading(method="groove-onset",grooveDeg="30")),sqrt(3)/2)
        self.assertEqual(f.coefficient(reading(method="steady-drag",angleDeg="",speedMmS="50",
                                               dragN=".5",lowN=".4",highN=".6")),.25)

    def test_missing_and_zero(self):
        a = reading(angleDeg="0")
        b = reading(id="t2",repeat="2",angleDeg="",missing="test stopped")
        group, = f.series({"t1":a,"t2":b},sources())
        self.assertEqual((group["mean"],group["sd"],group["count"],group["missing"]),(0.,None,1,1))
        for a in (reading(angleDeg="90"), reading(angleDeg="-2"), reading(angleDeg="nan"),
                  reading(grooveDeg="15"),reading(missing="interrupted"),reading(normalN="0"),
                  reading(method="steady-drag",angleDeg="",speedMmS="0",dragN="0",lowN="0",highN="0"),
                  reading(method="steady-drag",angleDeg="",speedMmS="1",dragN="2",lowN="1",highN="1.9")):
            with self.subTest(bad=a),self.assertRaises(ValueError):
                f.coefficient(a)

    def test_separate_directions(self):
        a,b,c = reading(),reading(id="b",direction="weft"),reading(id="c",direction="unknown")
        groups = f.series({"a":a,"b":b,"c":c},sources())
        self.assertEqual(len(groups),3)
        self.assertIsNone(groups[-1]["mean"])
        self.assertFalse(groups[-1]["resolved"])

    def test_holdout_and_provenance(self):
        first = reading()
        for bad in (reading(id="x",split="holdout",role="target",repeat="2"),
                    reading(id="x",material="silk"),reading(id="x")):
            with self.assertRaises(ValueError):
                f.series({"a":first,"b":bad},sources())
        a,b = (reading(id="x",split="holdout",role="target"),
               reading(id="y",split="holdout",role="proxy",repeat="2"))
        with self.assertRaises(ValueError):
            f.series({"x":a,"y":b},sources())
        with self.assertRaises(ValueError):
            f.series({"a":first},sources("simulation"))

    def test_fit_links(self):
        raw = {"t1":reading(),"t2":reading(id="t2",repeat="2")}
        r = f.validate_bindings({"b":binding()},sources(),raw)
        self.assertEqual(r[0]["value"],0.)
        for x in (binding(readings="t1"),binding(readings="t1|t1"),binding(readings="x|t1"),
                  binding(value="-1"),binding(newtonMmS="0"),binding(stepS="inf"),
                  binding(operation="clear"),binding(readings=""),binding(errorUnit="")):
            with self.subTest(bad=x),self.assertRaises(ValueError):
                f.validate_bindings({"b":x},sources(),raw)
        for x in (dict(face="back"),dict(direction="weft"),dict(direction="unknown"),
                  dict(split="holdout"),dict(normalN="20")):
            with self.assertRaises(ValueError):
                f.validate_bindings({"b":binding()},sources(),dict(raw,t2=reading(**x)))

    def test_object_pair(self):
        table = {("a","b"):binding(),("c","b"):binding(operation="clear",value=""),
                 ("a","d"):binding(operation="inherit",value="")}
        self.assertEqual(f.resolve(table,"a","b",.35),("override",0.))
        self.assertEqual(f.resolve(table,"c","b",.35),("clear",.35))
        self.assertEqual(f.resolve(table,"a","d",.12),("inherit",.12))
        self.assertEqual(f.resolve(table,"b","a",.35),("unknown",None))

    def test_templates_and_synthetic_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/"test"
            f.template(folder)
            self.assertEqual(f.check(folder)["physicalReadings"],0)
            with self.assertRaises(FileExistsError):
                f.template(folder)
            for table,entries in (("sources",list(sources().values())),
                                  ("readings",[reading(),reading(id="t2",repeat="2")]),
                                  ("bindings",[binding()])):
                with (folder/(table+".csv")).open("a",encoding="utf8",newline="") as stream:
                    csv.DictWriter(stream,f.TABLES[table]).writerows(entries)
            with self.assertRaises(ValueError):
                f.check(folder)
            self.assertEqual(f.check(folder,True)["physicalReadings"],0)
            with (folder/"readings.csv").open("w") as stream:
                stream.write("id,loadG\n")
            with self.assertRaises(ValueError):
                f.check(folder,True)


if __name__ == "__main__":
    unittest.main()
