"""The disassembler scripts, run against stand-ins for the hosts they are written for.

IDA, Binary Ninja and Ghidra cannot be run here, so these tests do not show that the
scripts work in them; `test_integrations_ghidra_live.py` does that for Ghidra, when asked
to. What these show is narrower: that each script, given a host that
behaves as the host's documentation says, makes the calls it means to, in a sensible
order, and skips what it means to skip. The stand-ins are written from the same
documentation as the scripts, so a mistake about what a host call does is in both and
none of this will find it. `docs/integrations.md` says the same to the reader.

Each stand-in implements only what its script calls.
"""

import sys
import types
from contextlib import contextmanager
from pathlib import Path

import pytest

import demangle

from .conftest import load_script

INTEGRATIONS = Path(__file__).parent.parent / "integrations"

SWIFT = "$s10Foundation4DataV5countSivg"
RUST = "_ZN4core3fmt9Formatter3pad17h9b2b3a0e5b4d1b31E"
ITANIUM = "_ZNSt6vectorIiSaIiEE9push_backERKi"
OVERLOAD_INT = "_ZN3Foo3barEi"
OVERLOAD_CHAR = "_ZN3Foo3barEc"

#: A Mach-O table: each name with the underscore Mach-O puts in front of the compiler's.
MACHO_NIM = "_area__mymod_u10"
MACHO_JNI = "_Java_com_example_Foo_bar"
MACHO_SWIFT = "_" + SWIFT


def stand_in(name, **attributes):
    module = types.ModuleType(name)
    vars(module).update(attributes)
    return module


def load(script, monkeypatch, modules):
    """The script, run as a module with `modules` standing in for the host's."""
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    return load_script(INTEGRATIONS / f"{script}.py", f"{script}_under_test")


class FakeIda:
    """What `demangle_ida.py` calls of IDAPython, with a database of names and comments."""

    SN_NOCHECK, SN_NOWARN, SN_FORCE = 0x1, 0x100, 0x800
    SEG_XTRN = 7
    f_ELF, f_MACHO = 18, 25

    def __init__(
        self, names, *, reads=None, imports=(), external=(), comments=None, segment_info=False, filetype=f_ELF
    ):
        self.names = names
        self.filetype = filetype
        self.segment_info = segment_info
        self.reads = reads or {}
        self.imports = set(imports)
        self.external = set(external)
        self.comments = dict(comments or {})
        self.renames = {}
        self.wait_box = []
        self.cancel_at = None

    def modules(self):
        return {
            "ida_bytes": stand_in("ida_bytes", get_cmt=self.get_cmt, set_cmt=self.set_cmt),
            "ida_ida": stand_in(
                "ida_ida", f_ELF=self.f_ELF, f_MACHO=self.f_MACHO, inf_get_filetype=lambda: self.filetype
            ),
            "ida_kernwin": stand_in(
                "ida_kernwin",
                show_wait_box=lambda text: self.wait_box.append(("show", text)),
                replace_wait_box=lambda text: self.wait_box.append(("replace", text)),
                hide_wait_box=lambda: self.wait_box.append(("hide", None)),
                user_cancelled=self.user_cancelled,
            ),
            "ida_nalt": stand_in("ida_nalt", get_import_module_qty=lambda: 2, enum_import_names=self.enum_import_names),
            "ida_name": stand_in(
                "ida_name",
                DQT_FULL=0,
                SN_NOCHECK=self.SN_NOCHECK,
                SN_NOWARN=self.SN_NOWARN,
                SN_FORCE=self.SN_FORCE,
                demangle_name=lambda name, mask, request: self.reads.get(name),
                set_name=self.set_name,
            ),
            "ida_segment": stand_in("ida_segment", SEG_XTRN=self.SEG_XTRN, **self.segment_calls()),
            "idautils": stand_in("idautils", Names=lambda: iter(self.names)),
        }

    def segment_calls(self):
        """`getseg` alone, as before IDA 9.4, or the 9.4 pair that replaces it and warns of it."""
        if not self.segment_info:
            return {"getseg": self.getseg}
        return {"segment_info_t": types.SimpleNamespace, "get_segment_info": self.get_segment_info}

    def get_cmt(self, address, repeatable):
        assert repeatable is True
        return self.comments.get(address)

    def set_cmt(self, address, text, repeatable):
        assert repeatable is True
        self.comments[address] = text
        return True

    def set_name(self, address, name, flags):
        self.renames[address] = (name, flags)
        return True

    def enum_import_names(self, module_index, callback):
        # The imports are in the first of two modules, so a script has to ask for both.
        if module_index == 0:
            for address in sorted(self.imports):
                assert callback(address, "imported", 0)
        return 1

    def getseg(self, address):
        return types.SimpleNamespace(type=self.SEG_XTRN) if address in self.external else None

    def get_segment_info(self, info, address):
        """IDA 9.4's replacement for `getseg`: fills `info` and says whether a segment is there."""
        if address not in self.external:
            return False
        info.get_type = lambda: self.SEG_XTRN
        return True

    def user_cancelled(self):
        if self.cancel_at is None:
            return False
        self.cancel_at -= 1
        return self.cancel_at < 0


@pytest.fixture
def ida(monkeypatch):
    """A function making a database of `names` and returning it with the script loaded against it."""

    def make(names, **kwargs):
        host = FakeIda(names, **kwargs)
        return types.SimpleNamespace(host=host, script=load("demangle_ida", monkeypatch, host.modules()))

    return make


IDA_TABLE = [(0x1000, SWIFT), (0x2000, "main"), (0x3000, ITANIUM), (0x4000, RUST)]

#: IDA reads the C++ name, the Rust one wrongly, and the Swift one not at all.
IDA_READS = {
    ITANIUM: "std::vector<int>::push_back(int const&)",
    RUST: "core::fmt::Formatter::pad::h9b2b3a0e5b4d1b31()",
}

SWIFT_READING = "Foundation.Data.count.getter : Swift.Int"


class TestIda:
    def test_the_default_comments_the_names_ida_did_not_read_and_renames_nothing(self, ida, capsys):
        session = ida(IDA_TABLE, reads=IDA_READS)
        session.script.run()
        assert session.host.comments == {0x1000: SWIFT_READING}
        assert session.host.renames == {}
        assert "1 changed" in capsys.readouterr().out

    def test_the_option_comments_the_names_ida_read_wrongly_too(self, ida, monkeypatch):
        session = ida(IDA_TABLE, reads=IDA_READS)
        monkeypatch.setattr(session.script, "ONLY_LEFT_MANGLED", False)
        session.script.run()
        assert session.host.comments[0x4000] == "core::fmt::Formatter::pad"
        assert session.host.comments[0x3000] == "std::vector<int, std::allocator<int>>::push_back(int const&)"

    def test_a_comment_somebody_wrote_is_kept_unless_asked_not_to(self, ida, monkeypatch, capsys):
        session = ida(IDA_TABLE, reads=IDA_READS, comments={0x1000: "my note"})
        session.script.run()
        assert session.host.comments == {0x1000: "my note"}
        assert "1 kept" in capsys.readouterr().out
        monkeypatch.setattr(session.script, "OVERWRITE_COMMENTS", True)
        session.script.run()
        assert session.host.comments == {0x1000: SWIFT_READING}

    def test_a_second_run_finds_nothing_to_change(self, ida, capsys):
        session = ida(IDA_TABLE, reads=IDA_READS)
        session.script.run()
        capsys.readouterr()
        session.script.run()
        assert "0 changed, 1 kept" in capsys.readouterr().out

    def test_name_mode_renames_and_leaves_ida_to_cope_with_what_it_does_not_accept(self, ida, monkeypatch):
        session = ida(IDA_TABLE, reads=IDA_READS)
        monkeypatch.setattr(session.script, "MODE", "name")
        session.script.run()
        # NOCHECK so IDA replaces what it rejects, NOWARN so it does not ask, FORCE so a taken name gets a suffix.
        assert session.host.renames == {0x1000: ("Foundation.Data.count.getter", 0x1 | 0x100 | 0x800)}
        assert session.host.comments == {}

    def test_name_mode_spells_the_parameters_when_asked(self, ida, monkeypatch):
        session = ida([(0x1000, OVERLOAD_INT)])
        monkeypatch.setattr(session.script, "MODE", "name")
        monkeypatch.setattr(session.script, "FORM", "full")
        session.script.run()
        assert session.host.renames[0x1000][0] == "Foo::bar(int)"

    def test_name_mode_leaves_the_import_table_and_the_external_segment_alone(self, ida, monkeypatch):
        session = ida([(0x1000, SWIFT), (0x2000, SWIFT), (0x3000, SWIFT)], imports={0x1000}, external={0x2000})
        monkeypatch.setattr(session.script, "MODE", "name")
        session.script.run()
        assert set(session.host.renames) == {0x3000}

    def test_comment_mode_leaves_the_external_segment_alone_but_not_the_import_table(self, ida):
        session = ida([(0x1000, SWIFT), (0x2000, SWIFT), (0x3000, SWIFT)], imports={0x1000}, external={0x2000})
        session.script.run()
        assert set(session.host.comments) == {0x1000, 0x3000}

    @pytest.mark.parametrize("segment_info", [False, True], ids=["getseg", "get_segment_info"])
    def test_the_external_segment_is_found_with_either_segment_call(self, ida, monkeypatch, segment_info):
        session = ida([(0x2000, SWIFT), (0x3000, SWIFT)], external={0x2000}, segment_info=segment_info)
        monkeypatch.setattr(session.script, "MODE", "name")
        session.script.run()
        assert set(session.host.renames) == {0x3000}

    def test_comment_mode_has_no_reason_to_leave_them(self, ida):
        session = ida([(0x1000, SWIFT)], imports={0x1000})
        session.script.run()
        assert 0x1000 in session.host.comments

    def test_a_dry_run_changes_nothing_and_says_what_it_would(self, ida, monkeypatch, capsys):
        session = ida(IDA_TABLE, reads=IDA_READS)
        monkeypatch.setattr(session.script, "DRY_RUN", True)
        session.script.run()
        output = capsys.readouterr().out
        assert session.host.comments == {} and session.host.renames == {}
        assert "1 would change" in output and SWIFT in output

    def test_the_report_is_cut_at_the_limit_and_says_how_much_more(self, ida, monkeypatch, capsys):
        session = ida([(address, SWIFT) for address in range(0x1000, 0x1005)])
        monkeypatch.setattr(session.script, "REPORT_LIMIT", 2)
        session.script.run()
        output = capsys.readouterr().out
        assert output.count(" -> ") == 2
        assert "5 changed" in output and "3 more not listed" in output

    def test_cancelling_while_reading_leaves_the_database_as_it_was(self, ida, monkeypatch, capsys):
        session = ida([(address, SWIFT) for address in range(0x1000, 0x1010)])
        monkeypatch.setattr(session.script, "STRIDE", 4)
        session.host.cancel_at = 2
        session.script.run()
        assert session.host.comments == {}
        assert "cancelled" in capsys.readouterr().out
        assert session.host.wait_box[-1] == ("hide", None)

    def test_the_wait_box_is_closed_when_a_call_fails(self, ida):
        session = ida(IDA_TABLE, reads=IDA_READS)

        def fail(address, repeatable):
            raise RuntimeError("database is read only")

        session.script.ida_bytes.get_cmt = fail
        with pytest.raises(RuntimeError, match="read only"):
            session.script.run()
        assert session.host.wait_box[0][0] == "show" and session.host.wait_box[-1] == ("hide", None)

    def test_a_mach_o_name_is_read_without_its_leading_underscore(self, ida):
        table = [(0x1000, MACHO_NIM), (0x2000, MACHO_JNI), (0x3000, MACHO_SWIFT), (0x4000, "_main")]
        session = ida(table, filetype=FakeIda.f_MACHO)
        session.script.run()
        assert session.host.comments == {
            0x1000: "mymod.area",
            0x2000: "com.example.Foo.bar",
            0x3000: SWIFT_READING,
        }

    def test_an_elf_name_keeps_its_leading_underscore(self, ida):
        session = ida([(0x1000, MACHO_NIM), (0x2000, MACHO_JNI)])
        session.script.run()
        assert session.host.comments == {0x1000: "mymod._area"}

    @pytest.mark.parametrize(("setting", "comment"), [(True, "mymod.area"), (False, "mymod._area")])
    def test_the_setting_overrides_the_file_type(self, ida, monkeypatch, setting, comment):
        session = ida([(0x1000, MACHO_NIM)], filetype=FakeIda.f_MACHO if not setting else FakeIda.f_ELF)
        monkeypatch.setattr(session.script, "LEADING_UNDERSCORE", setting)
        session.script.run()
        assert session.host.comments == {0x1000: comment}

    @pytest.mark.parametrize(("setting", "value"), [("MODE", "rename"), ("FORM", "long")])
    def test_a_setting_that_means_nothing_is_refused_before_ida_is_touched(self, ida, monkeypatch, setting, value):
        session = ida(IDA_TABLE)
        monkeypatch.setattr(session.script, setting, value)
        with pytest.raises(ValueError, match=setting):
            session.script.run()
        assert session.host.wait_box == []

    def test_a_setting_the_library_refuses_is_refused_before_ida_is_touched(self, ida, monkeypatch):
        session = ida(IDA_TABLE)
        monkeypatch.setattr(session.script, "LANGUAGES", ("swfit",))
        with pytest.raises(ValueError, match="swfit"):
            session.script.run()
        assert session.host.wait_box == []

    @pytest.mark.parametrize(("mode", "form"), [("comment", "short"), ("name", "full")])
    def test_modes_that_do_not_use_short_names_never_call_signature(self, ida, monkeypatch, mode, form):
        def forbid(*args, **kwargs):
            raise AssertionError("demangle.signature() should not be called")

        session = ida([(0x1000, SWIFT), (0x2000, ITANIUM)])
        monkeypatch.setattr(session.script, "MODE", mode)
        monkeypatch.setattr(session.script, "FORM", form)
        monkeypatch.setattr(demangle, "signature", forbid)
        session.script.run()
        if mode == "comment":
            assert session.host.comments[0x1000] == SWIFT_READING
        else:
            assert session.host.renames[0x1000][0] == SWIFT_READING


class FakeBinaryNinja:
    """What `demangle_binja.py` calls of the Binary Ninja API."""

    def __init__(self):
        self.commands = []
        self.log = []

    def modules(self):
        outer = self

        class BackgroundTaskThread:
            def __init__(self, initial_progress_text="", can_cancel=False):
                self.progress = initial_progress_text
                self.can_cancel = can_cancel
                self.cancelled = False
                self.finished = False

            def finish(self):
                self.finished = True

        class Symbol:
            # The constructor's signature as the API documents it
            # (https://api.binary.ninja/binaryninja.types-module.html), with no `**kwargs`:
            # a keyword the real one does not take is a TypeError here too, and a keyword
            # left out is seen in what reaches `define_user_symbol`.
            def __init__(
                self, sym_type, addr, short_name, full_name=None, raw_name=None, binding=None, namespace=None, ordinal=0
            ):
                self.type, self.address = sym_type, addr
                self.short_name = short_name
                self.full_name = full_name or short_name
                self.raw_name = raw_name or self.full_name
                self.binding, self.namespace, self.ordinal = binding, namespace, ordinal

        class PluginCommand:
            @staticmethod
            def register(name, description, action, is_valid=None):
                outer.commands.append((name, action))

        symbol_type = types.SimpleNamespace(
            FunctionSymbol="function", DataSymbol="data", ImportedFunctionSymbol="imported", ExternalSymbol="external"
        )
        return {
            "binaryninja": stand_in(
                "binaryninja",
                BackgroundTaskThread=BackgroundTaskThread,
                PluginCommand=PluginCommand,
                Symbol=Symbol,
                SymbolType=symbol_type,
                log_info=lambda text: self.log.append(("info", text)),
                log_error=lambda text: self.log.append(("error", text)),
            )
        }


class FakeView:
    """A `BinaryView`: symbols, and a record of what was done to them in what order."""

    def __init__(self, symbols, fail_on=(), view_type="ELF"):
        self.symbols = symbols
        self.fail_on = set(fail_on)
        self.view_type = view_type
        self.events = []

    def get_symbols(self):
        return self.symbols

    @contextmanager
    def undoable_transaction(self):
        self.events.append("begin transaction")
        yield
        self.events.append("end transaction")

    @contextmanager
    def bulk_modify_symbols(self):
        self.events.append("begin bulk")
        yield
        self.events.append("end bulk")

    def undefine_user_symbol(self, symbol):
        self.events.append(("undefine", symbol.raw_name))

    def define_user_symbol(self, symbol):
        if symbol.raw_name in self.fail_on:
            raise RuntimeError("refused")
        self.events.append(("define", symbol))

    def defined(self):
        return [event[1] for event in self.events if isinstance(event, tuple) and event[0] == "define"]

    def undefined(self):
        return [event[1] for event in self.events if isinstance(event, tuple) and event[0] == "undefine"]


class Task:
    def __init__(self, cancelled=False):
        self.progress = ""
        self.cancelled = cancelled


@pytest.fixture
def binja(monkeypatch):
    host = FakeBinaryNinja()
    script = load("demangle_binja", monkeypatch, host.modules())

    def symbol(kind, address, raw, *, full=None, auto=True):
        made = script.Symbol(kind, address, full or raw, full_name=full or raw, raw_name=raw)
        made.auto, made.binding, made.namespace, made.ordinal = auto, "global", "ns", 7
        return made

    return types.SimpleNamespace(host=host, script=script, symbol=symbol)


class TestBinaryNinja:
    def test_loading_it_registers_one_command_in_a_menu_of_its_own(self, binja):
        assert [name for name, _action in binja.host.commands] == ["Demangle\\Label mangled symbols"]

    def test_running_the_command_starts_a_background_task_on_the_view(self, binja, monkeypatch):
        started = []

        class Recording:
            def __init__(self, bv):
                self.bv = bv

            def start(self):
                started.append(self.bv)

        monkeypatch.setattr(binja.script, "DemangleTask", Recording)
        view = FakeView([])
        binja.host.commands[0][1](view)
        assert started == [view]

    def test_the_task_can_be_cancelled_and_says_what_it_is_doing(self, binja):
        task = binja.script.DemangleTask(FakeView([]))
        assert task.can_cancel and task.progress == "Demangle: reading symbols"

    def test_a_symbol_binary_ninja_left_mangled_gains_a_short_and_a_full_name(self, binja):
        view = FakeView([binja.symbol("function", 0x1000, SWIFT)])
        binja.script.label_symbols(view, Task())
        (defined,) = view.defined()
        assert defined.type == "function" and defined.address == 0x1000
        assert defined.short_name == "Foundation.Data.count.getter"
        assert defined.full_name == SWIFT_READING
        assert defined.raw_name == SWIFT
        assert (defined.binding, defined.namespace, defined.ordinal) == ("global", "ns", 7)

    def test_the_short_name_can_be_the_full_one(self, binja, monkeypatch):
        def forbid(*args, **kwargs):
            raise AssertionError("demangle.signature() should not be called")

        monkeypatch.setattr(binja.script, "FORM", "full")
        monkeypatch.setattr(demangle, "signature", forbid)
        view = FakeView([binja.symbol("function", 0x1000, SWIFT)])
        binja.script.label_symbols(view, Task())
        (defined,) = view.defined()
        assert defined.short_name == defined.full_name == SWIFT_READING

    def test_what_binary_ninja_read_and_what_is_not_the_binarys_own_is_left_alone(self, binja):
        view = FakeView(
            [
                binja.symbol("function", 0x1000, ITANIUM, full="std::vector<int>::push_back(int const&)"),
                binja.symbol("imported", 0x2000, SWIFT),
                binja.symbol("external", 0x3000, SWIFT),
                binja.symbol("data", 0x4000, "main"),
            ]
        )
        binja.script.label_symbols(view, Task())
        assert view.events == []
        assert "0 readable" in binja.host.log[-1][1]

    def test_the_option_relabels_what_binary_ninja_read_too(self, binja, monkeypatch):
        monkeypatch.setattr(binja.script, "ONLY_LEFT_MANGLED", False)
        view = FakeView([binja.symbol("function", 0x1000, RUST, full="core::fmt::Formatter::pad::h9b2b3a0e5b4d1b31()")])
        binja.script.label_symbols(view, Task())
        assert [symbol.full_name for symbol in view.defined()] == ["core::fmt::Formatter::pad"]

    def test_a_user_symbol_is_undefined_first_and_an_auto_one_is_not(self, binja):
        view = FakeView([binja.symbol("function", 0x1000, SWIFT, auto=False), binja.symbol("function", 0x2000, RUST)])
        binja.script.label_symbols(view, Task())
        assert view.undefined() == [SWIFT]
        undefine = view.events.index(("undefine", SWIFT))
        define = next(i for i, event in enumerate(view.events) if isinstance(event, tuple) and event[0] == "define")
        assert undefine < define

    def test_a_user_symbol_beside_its_auto_symbol_is_the_one_read(self, binja):
        auto = binja.symbol("function", 0x1000, SWIFT)
        earlier = binja.symbol("function", 0x1000, SWIFT, full=SWIFT_READING, auto=False)
        for symbols in ([auto, earlier], [earlier, auto]):
            view = FakeView(symbols)
            binja.script.label_symbols(view, Task())
            assert view.events == []
            assert "1 symbols read, 0 readable" in binja.host.log[-1][1]

    def test_aliases_at_one_address_are_labelled_once_and_then_left_alone(self, binja, monkeypatch):
        monkeypatch.setattr(binja.script, "ONLY_LEFT_MANGLED", False)
        first = binja.symbol("function", 0x1000, ITANIUM, full="std::vector<int>::push_back(int const&)")
        second = binja.symbol("function", 0x1000, RUST, full="core::fmt::Formatter::pad::h9b2b3a0e5b4d1b31()")
        view = FakeView([first, second])
        binja.script.label_symbols(view, Task())
        assert [symbol.raw_name for symbol in view.defined()] == [ITANIUM]
        (defined,) = view.defined()
        defined.auto = False
        view = FakeView([first, second, defined])
        binja.script.label_symbols(view, Task())
        assert view.events == []

    def test_an_address_holding_several_user_symbols_is_left_alone(self, binja, monkeypatch):
        # Binary Ninja's DWARF import puts a user symbol for each discarded function at the
        # image base. Defining one more there drops another, and Undo does not restore it.
        monkeypatch.setattr(binja.script, "ONLY_LEFT_MANGLED", False)
        crowded = [
            binja.symbol("function", 0x400000, "__elf_header", auto=False),
            binja.symbol("function", 0x400000, SWIFT, auto=False),
            binja.symbol("function", 0x400000, RUST, auto=False),
        ]
        view = FakeView([*crowded, binja.symbol("function", 0x1000, SWIFT)])
        binja.script.label_symbols(view, Task())
        assert view.undefined() == []
        assert [(symbol.address, symbol.raw_name) for symbol in view.defined()] == [(0x1000, SWIFT)]
        summary = binja.host.log[-1][1]
        assert "1 symbols read" in summary
        assert "1 address with several user symbols left alone" in summary

    def test_it_is_one_undoable_step_with_the_symbol_table_rebuilt_once(self, binja):
        view = FakeView([binja.symbol("function", 0x1000, SWIFT), binja.symbol("function", 0x2000, RUST)])
        binja.script.label_symbols(view, Task())
        assert view.events[:2] == ["begin transaction", "begin bulk"]
        assert view.events[-2:] == ["end bulk", "end transaction"]
        assert len(view.defined()) == 2

    def test_a_symbol_that_fails_does_not_undo_the_others(self, binja):
        view = FakeView(
            [binja.symbol("function", 0x1000, SWIFT), binja.symbol("function", 0x2000, RUST)], fail_on={SWIFT}
        )
        binja.script.label_symbols(view, Task())
        assert view.events[-1] == "end transaction"
        assert [symbol.raw_name for symbol in view.defined()] == [RUST]
        assert ("error", f"Demangle: 0x1000  {SWIFT}: refused") in binja.host.log
        assert "1 failed" in binja.host.log[-1][1]

    def test_a_dry_run_opens_no_transaction(self, binja, monkeypatch):
        monkeypatch.setattr(binja.script, "DRY_RUN", True)
        view = FakeView([binja.symbol("function", 0x1000, SWIFT)])
        binja.script.label_symbols(view, Task())
        assert view.events == []
        assert "1 would change" in binja.host.log[-1][1]

    def test_a_cancel_changes_nothing(self, binja):
        view = FakeView([binja.symbol("function", 0x1000, SWIFT)])
        binja.script.label_symbols(view, Task(cancelled=True))
        assert view.events == []

    def test_a_cancel_between_progress_updates_stops_the_writing(self, binja):
        view = FakeView([binja.symbol("function", 0x1000, SWIFT), binja.symbol("function", 0x2000, SWIFT)])

        class CancelAfterFirstWrite(Task):
            @property
            def cancelled(self):
                return bool(view.defined())

            @cancelled.setter
            def cancelled(self, value):
                pass

        binja.script.label_symbols(view, CancelAfterFirstWrite())
        assert len(view.defined()) == 1
        assert "1 changed" in binja.host.log[-1][1] and "cancelled" in binja.host.log[-1][1]

    def test_a_mach_o_name_is_read_without_its_leading_underscore(self, binja):
        symbols = [
            binja.symbol("function", 0x1000, MACHO_NIM),
            binja.symbol("function", 0x2000, MACHO_JNI),
            binja.symbol("function", 0x3000, MACHO_SWIFT),
            binja.symbol("data", 0x4000, "_main"),
        ]
        view = FakeView(symbols, view_type="Mach-O")
        binja.script.label_symbols(view, Task())
        assert [(symbol.raw_name, symbol.full_name) for symbol in view.defined()] == [
            (MACHO_NIM, "mymod.area"),
            (MACHO_JNI, "com.example.Foo.bar"),
            (MACHO_SWIFT, SWIFT_READING),
        ]

    def test_an_elf_name_keeps_its_leading_underscore(self, binja):
        view = FakeView([binja.symbol("function", 0x1000, MACHO_NIM), binja.symbol("function", 0x2000, MACHO_JNI)])
        binja.script.label_symbols(view, Task())
        assert [symbol.full_name for symbol in view.defined()] == ["mymod._area"]

    @pytest.mark.parametrize(("setting", "full"), [(True, "mymod.area"), (False, "mymod._area")])
    def test_the_setting_overrides_the_view_type(self, binja, monkeypatch, setting, full):
        monkeypatch.setattr(binja.script, "LEADING_UNDERSCORE", setting)
        view = FakeView([binja.symbol("function", 0x1000, MACHO_NIM)], view_type="ELF" if setting else "Mach-O")
        binja.script.label_symbols(view, Task())
        assert [symbol.full_name for symbol in view.defined()] == [full]

    def test_a_setting_that_means_nothing_is_refused(self, binja, monkeypatch):
        monkeypatch.setattr(binja.script, "FORM", "long")
        with pytest.raises(ValueError, match="FORM"):
            binja.script.label_symbols(FakeView([]), Task())

    def test_the_task_always_finishes_and_reports_what_went_wrong(self, binja):
        task = binja.script.DemangleTask(FakeView(None))  # a view that cannot list its symbols
        task.run()
        assert task.finished
        assert binja.host.log[0][0] == "error"


class FakeAddress:
    def __init__(self, offset):
        self.offset = offset

    def getOffset(self):
        return self.offset

    def __eq__(self, other):
        return isinstance(other, FakeAddress) and other.offset == self.offset

    def __hash__(self):
        return hash(self.offset)

    def __str__(self):
        return f"{self.offset:08x}"


class FakeSymbol:
    def __init__(self, table, offset, name, *, kind="label", source="imported", external=False, primary=True):
        self.table, self.address = table, FakeAddress(offset)
        self.name, self.kind, self.source = name, kind, source
        self.external, self.primary = external, primary

    def getName(self):
        return self.name

    def setName(self, name, source):
        if any(other.name == name for other in self.table.symbols if other is not self):
            raise ValueError("DuplicateNameException")
        self.name = name
        self.table.renamed.append((self.address.offset, name, source))

    def getAddress(self):
        return self.address

    def isExternal(self):
        return self.external

    def isPrimary(self):
        return self.primary

    def getSource(self):
        return self.source

    def getSymbolType(self):
        return self.kind


class FakeTable:
    def __init__(self):
        self.symbols = []
        self.renamed = []
        self.created = []

    def add(self, *args, **kwargs):
        symbol = FakeSymbol(self, *args, **kwargs)
        self.symbols.append(symbol)
        return symbol

    def getAllSymbols(self, include_dynamic):
        assert include_dynamic is False
        return list(self.symbols)

    def getPrimarySymbol(self, address):
        return next(s for s in self.symbols if s.address == address and s.primary)

    def createLabel(self, address, name, source):
        self.created.append((address.offset, name, source))


class FakeMonitor:
    def __init__(self, cancel_after=None):
        self.messages, self.progress, self.cancel_after = [], [], cancel_after

    def initialize(self, maximum):
        self.maximum = maximum

    def setMessage(self, message):
        self.messages.append(message)

    def setProgress(self, value):
        self.progress.append(value)

    def isCancelled(self):
        if self.cancel_after is None:
            return False
        self.cancel_after -= 1
        return self.cancel_after < 0


@pytest.fixture
def ghidra(monkeypatch):
    sources = types.SimpleNamespace(DEFAULT="default", USER_DEFINED="user", IMPORTED="imported")
    kinds = types.SimpleNamespace(LABEL="label", FUNCTION="function", NAMESPACE="namespace")
    utilities = types.SimpleNamespace(replaceInvalidChars=lambda text, underscore: text.replace(" ", "_"))
    modules = {
        "ghidra": stand_in("ghidra"),
        "ghidra.program": stand_in("ghidra.program"),
        "ghidra.program.model": stand_in("ghidra.program.model"),
        "ghidra.program.model.symbol": stand_in(
            "ghidra.program.model.symbol", SourceType=sources, SymbolType=kinds, SymbolUtilities=utilities
        ),
    }
    table = FakeTable()
    return types.SimpleNamespace(
        script=load("demangle_ghidra", monkeypatch, modules),
        table=table,
        program=FakeProgram(table),
    )


class FakeProgram:
    """A `Program`: its symbol table, and the format Ghidra's loader names, as `getExecutableFormat` does."""

    ELF = "Executable and Linking Format (ELF)"
    MACHO = "Mac OS X Mach-O"

    def __init__(self, table):
        self.table = table
        self.executable_format = self.ELF

    def getSymbolTable(self):
        return self.table

    def getExecutableFormat(self):
        return self.executable_format


class TestGhidra:
    def test_it_declares_the_runtime_ghidra_needs_to_run_it_as_python_3(self):
        header = (INTEGRATIONS / "demangle_ghidra.py").read_text(encoding="utf-8").splitlines()[:5]
        assert "# @runtime PyGhidra" in header and any(line.startswith("# @category ") for line in header)

    def test_a_mangled_label_is_renamed_and_the_mangled_name_kept_beside_it(self, ghidra):
        ghidra.table.add(0x1000, SWIFT, kind="function")
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed == [(0x1000, "Foundation.Data.count.getter", "user")]
        assert ghidra.table.created == [(0x1000, SWIFT, "imported")]

    def test_the_original_can_be_let_go(self, ghidra, monkeypatch):
        monkeypatch.setattr(ghidra.script, "KEEP_ORIGINAL", False)
        ghidra.table.add(0x1000, SWIFT)
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed and ghidra.table.created == []

    def test_what_is_not_a_name_of_the_binarys_own_is_left_alone(self, ghidra):
        ghidra.table.add(0x1000, SWIFT, external=True)
        ghidra.table.add(0x2000, SWIFT, source="default")
        ghidra.table.add(0x3000, SWIFT, kind="namespace")
        ghidra.table.add(0x4000, "main")
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed == []

    def test_a_mach_o_name_is_read_without_its_leading_underscore(self, ghidra):
        ghidra.program.executable_format = FakeProgram.MACHO
        ghidra.table.add(0x1000, MACHO_NIM)
        ghidra.table.add(0x2000, MACHO_JNI)
        ghidra.table.add(0x3000, MACHO_SWIFT)
        ghidra.table.add(0x4000, "_main")
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed == [
            (0x1000, "mymod.area", "user"),
            (0x2000, "com.example.Foo.bar", "user"),
            (0x3000, "Foundation.Data.count.getter", "user"),
        ]
        assert [name for _, name, _ in ghidra.table.created] == [MACHO_NIM, MACHO_JNI, MACHO_SWIFT]

    def test_an_elf_name_keeps_its_leading_underscore(self, ghidra):
        ghidra.table.add(0x1000, MACHO_NIM)
        ghidra.table.add(0x2000, MACHO_JNI)
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed == [(0x1000, "mymod._area", "user")]

    @pytest.mark.parametrize(("setting", "name"), [(True, "mymod.area"), (False, "mymod._area")])
    def test_the_setting_overrides_the_executable_format(self, ghidra, monkeypatch, setting, name):
        monkeypatch.setattr(ghidra.script, "LEADING_UNDERSCORE", setting)
        ghidra.program.executable_format = FakeProgram.ELF if setting else FakeProgram.MACHO
        ghidra.table.add(0x1000, MACHO_NIM)
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed == [(0x1000, name, "user")]

    def test_a_program_with_no_format_is_not_mach_o(self, ghidra):
        ghidra.program.executable_format = None
        assert ghidra.script.is_macho(ghidra.program) is False

    def test_a_name_ghidra_has_already_put_a_readable_one_in_front_of_is_left_alone(self, ghidra):
        """Its demangler leaves the mangled name behind as a second label; that is not work to do."""
        ghidra.table.add(0x1000, "Foundation.Data.count.getter")
        ghidra.table.add(0x1000, SWIFT, primary=False)
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed == [] and ghidra.table.created == []

    def test_the_full_name_has_its_spaces_cleaned_by_ghidra_and_not_by_the_script(self, ghidra, monkeypatch):
        def forbid(*args, **kwargs):
            raise AssertionError("demangle.signature() should not be called")

        monkeypatch.setattr(ghidra.script, "FORM", "full")
        monkeypatch.setattr(demangle, "signature", forbid)
        ghidra.table.add(0x1000, "_ZN3Foo3barEPKc")
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed[0][1] == "Foo::bar(char_const*)"

    def test_overloads_share_a_short_name_and_the_second_gets_its_address(self, ghidra):
        ghidra.table.add(0x1000, OVERLOAD_INT)
        ghidra.table.add(0x2000, OVERLOAD_CHAR)
        ghidra.script.main(ghidra.program, FakeMonitor())
        renamed = [(offset, name) for offset, name, _ in ghidra.table.renamed]
        assert renamed == [(0x1000, "Foo::bar"), (0x2000, "Foo::bar_00002000")]

    def test_a_failed_rename_is_counted_and_the_rest_go_on(self, ghidra, capsys):
        broken = ghidra.table.add(0x1000, SWIFT)

        def refuse(name, source):
            raise ValueError("InvalidInputException")

        broken.setName = refuse
        ghidra.table.add(0x2000, RUST)
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert [offset for offset, _, _ in ghidra.table.renamed] == [0x2000]
        assert "1 failed" in capsys.readouterr().out

    def test_a_dry_run_renames_nothing(self, ghidra, monkeypatch, capsys):
        monkeypatch.setattr(ghidra.script, "DRY_RUN", True)
        ghidra.table.add(0x1000, SWIFT)
        ghidra.script.main(ghidra.program, FakeMonitor())
        assert ghidra.table.renamed == [] and ghidra.table.created == []
        assert "1 would change" in capsys.readouterr().out

    def test_a_cancel_while_reading_renames_nothing(self, ghidra, monkeypatch, capsys):
        monkeypatch.setattr(ghidra.script, "STRIDE", 2)
        for offset in range(0x1000, 0x1008):
            ghidra.table.add(offset, SWIFT)
        ghidra.script.main(ghidra.program, FakeMonitor(cancel_after=1))
        assert ghidra.table.renamed == []
        assert "cancelled" in capsys.readouterr().out

    def test_the_monitor_is_told_what_the_script_is_doing(self, ghidra):
        ghidra.table.add(0x1000, SWIFT)
        monitor = FakeMonitor()
        ghidra.script.main(ghidra.program, monitor)
        assert monitor.messages == ["Reading symbols", "Labelling symbols"]

    def test_a_setting_that_means_nothing_is_refused(self, ghidra, monkeypatch):
        monkeypatch.setattr(ghidra.script, "FORM", "long")
        with pytest.raises(ValueError, match="FORM"):
            ghidra.script.main(ghidra.program, FakeMonitor())
