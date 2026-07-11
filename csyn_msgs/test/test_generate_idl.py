import importlib.util
import pathlib
import sys
import tempfile
import unittest


GENERATOR_PATH = pathlib.Path(__file__).parents[1] / "cmake" / "generate_idl.py"
SPEC = importlib.util.spec_from_file_location("generate_idl", GENERATOR_PATH)
generate_idl = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = generate_idl
SPEC.loader.exec_module(generate_idl)


class GenerateIdlTest(unittest.TestCase):
    def test_generates_nested_types_enums_vectors_and_unions(self):
        schema = """
        namespace synapse.topic;
        enum State:ubyte { Unknown = 0, Ready = 3 }
        enum Flags:ushort (bit_flags) { First = 0, Last = 3 }
        struct Position { x:float; y:float; }
        table Sample { state:State = Ready; position:Position; data:[ubyte]; }
        union Payload { Sample }
        table Envelope { payload:Payload; }
        """
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            (root / "schema.fbs").write_text(schema, encoding="utf-8")
            definitions = generate_idl.load_definitions(root)
            output = root / "generated" / "msg"
            paths = generate_idl.Generator("csyn_msgs", definitions).write(output)

            self.assertEqual(6, len(paths))
            sample = (output / "Sample.idl").read_text(encoding="utf-8")
            self.assertIn('#include "csyn_msgs/msg/Position.idl"', sample)
            self.assertIn("uint8 state;", sample)
            self.assertIn("csyn_msgs::msg::Position position;", sample)
            self.assertIn("sequence<uint8> data;", sample)

            flags = (output / "Flags.idl").read_text(encoding="utf-8")
            self.assertIn("const uint16 FIRST = 1;", flags)
            self.assertIn("const uint16 LAST = 8;", flags)
            self.assertIn("const uint16 ANY = 9;", flags)

            payload = (output / "Payload.idl").read_text(encoding="utf-8")
            self.assertIn("const uint8 SAMPLE = 1;", payload)
            self.assertIn("sequence<uint8> data;", payload)

            rust = generate_idl.Generator("csyn_msgs", definitions).render_rust_conversions()
            self.assertIn("pub fn position_from_synapse", rust)
            self.assertIn("synapse_fbs::topic::Position::new", rust)


if __name__ == "__main__":
    unittest.main()
