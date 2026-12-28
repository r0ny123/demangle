# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html). Besides Keep a Changelog's
categories, a release may have a **Conformance** section, for what was measured against
the reference demanglers, and a **Performance** section.

## [Unreleased]

### Fixed

- **A Rust `dyn` trait named by a back-reference counts toward the reread budget.** It
  was the one back-reference that didn't, so a name pointing many `dyn` bounds at one
  impl path, whose long prefix prints as `<()>`, read that path again each time: 29 KB
  took five seconds.
- **A g++ 2.x count of many digits is read in linear time.** Its value was built a digit
  at a time, so a 64 KB run of digits took most of a second under `language="gnuv2"`.
  Past ten digits a count is larger than any name, and is no longer worked out.
- **The Itanium and Objective-C parsers refuse a run of thousands of digits.** An
  Objective-C protocol's length, a vector dimension written as an expression, and a
  block's length or number went to `int()`, whose own `ValueError` escaped
  `itanium.parse()` and `parse_objc_symbol()`. `demangle()` already refused them.
- **The command line escapes bidirectional controls in the names it complains about.** It
  escaped C0, DEL and C1 there, but wrote U+202A to U+202E and U+2066 to U+2069 as they
  came, which reorder the rest of the line on a terminal.

### Performance

- **The command line reads a repeated name once in every mode.** Only a plain run and
  `--json-lines` did. Under `--simplified`, `--keep-hash`, a suppression flag, `--tree`,
  `--json`, `--types` or a part of the name, 40,000 lines of a few names took five to
  eight times as long as a plain run.

## [0.9.10] - 2026-12-28

### Fixed

- **Swift reads the `_AnyReference` layout constraint.** Upstream added it as `O` after
  `Rl`, and a name carrying it came back undemangled. The Swift reference build moves to
  swiftlang/swift `main` @ `3d3bd1c7`.
- **Every level of an Itanium name counts toward `max_depth`.** A name local to a function
  that is itself local to another added nothing to the depth, so a caller's bound never
  stopped one, as it stops nested types and scopes. Nor did a vendor qualifier on another,
  a pack in a pack, or a function that an `enable_if` condition names.
- **An Itanium name is charged for all of the text it builds.** A pointer or a function
  type over a back-reference, each prefix of a module name and the members of a pack
  expansion were left out of the total, so a 40 KB name could take a gigabyte. The same
  goes for the walks that leave no text: `&` or `const` written over a wide pack, and a
  conversion operator in the scope of many arguments. Past the bound they are a
  `LimitExceeded`. No name of the 1.6 million tried reads differently.
- **An Itanium name has one budget however often it is read.** A name that can't be read is
  tried again under each numbering rule that could fit it, and each try could spend as
  much as the first. Reading the text again counts as well now.
- **A constructor drops its class's ABI tags in linear time.** They were looked for from
  every bracket in the class's name.
- **The type of an MSVC `auto` template argument counts toward the output bound.** Only
  the value is printed, so `$M` could name a long type thousands of times unseen.
- **The dispatch table no longer grows with the text it filters.** It kept an entry for
  every character a name was ever seen to start with; those no scheme lists share one.
- **The CodeWarrior, D, g++ 2.x, Nim and Swift readers check `max_input` themselves.** The
  plugins did, but `demangle_codewarrior()`, `parse_d_symbol()`, `demangle_gnuv2()`,
  `parse_nim_symbol()` and Swift's `demangle_symbol()`, `demangle_type()` and
  `demangle_old_symbol()` can be called on their own, and read a name of any length.
  `parse_d_symbol()` holds the text it returns to `max_output` too.
- **CodeWarrior parameter lists are read in linear time on PyPy.** A long run of
  qualifiers took twenty seconds there, and a few hundredths of one on CPython.
- **`elf_image()` cuts the dynamic segment out once.** It did so for each header that
  named one, and every header can name the whole file.
- **`ContextResolver` stops at a type whose import info never ends.** The compiler writes
  three strings at most after a type's name; the walk went on for as long as the image did.
- **`to_dict()` writes the same `$ref`s whatever else is being parsed.** The table of
  shared leaves was emptied when it filled up, in the middle of another thread's parse if
  one was running, and a leaf that thread had already read came back as a second node.
- **A template named in a lambda's parameters no longer stands in for the lambda's own.**
  `[]<class... T>(std::tuple<T...>)` printed `std::tuple<auto...>`, and an `auto&&` after
  a `std::vector<char>&` printed as `char&&`. A template in a Clang `enable_if` condition
  did the same to the function's parameters, and a `>` in a condition had brackets it
  doesn't need there.
- **A conversion operator called in a signature stays there.** After
  `decltype(t.operator bool())`, the next template in the name printed as
  `operator bool<int>` instead of itself. One whose type names a parameter that isn't
  there is refused, as both references do.
- **The typeinfo and vtable of a type made from a generic lambda are read.** Both came
  back undemangled, as did those of a template over the address of another, `A<&g<int>>`.
- **A constrained friend of a class outside any namespace is read.** Clang marks a friend
  template with `F` wherever the class is, and only a nested name was looked at for it, so
  the `operator==` of `std::counted_iterator` was refused.
- **What a constraint and a signature share reads right in both.** A type first written in
  one and referred back to in the other printed as the parameter's name:
  `std::ranges::sort` from Clang took a `T`, and `requires C<T*>` followed an `int*`. A
  clause that names a static member of its own class template, as `std::ranges::subrange`'s
  constructors do, was refused, and so was a constrained conversion operator like
  `template<Same<T> U> operator U*()`.
- **`std::chrono::duration_cast` from g++ is read.** So are `ceil`, `time_point_cast` and
  the `operator=` of `std::function`: the default style lost count of the names after a
  `Trait<T>::value` whose scope began with a back-reference, and refused the name or took
  the wrong type for a later one.
- **A decltype that opens a nested name can be referred back to.** After
  `typename decltype(t)::type`, a second `decltype(t)` printed as the whole of the first
  type, or the name was refused.
- **A constrained `auto` takes no place in the substitution table.** Clang writes one for
  a function template that returns `C auto`, and every later back-reference in the name
  meant the type before the right one. Under Apple's rule it still counts, as `auto` does.
- **g++ 14's constrained template parameters are read.** For `ns::Like<T> U` it writes the
  concept's arguments after its closed name and gives the concept no place in the
  substitution table, where Clang does neither, so a signature took the wrong types or the
  name was refused. The `operator<=>` of `std::optional` was one. `-> ns::Like<U>` in a
  requires-expression is written the same way.
- **A second local class of the same name reads like the first.** The number that tells
  the two apart hid what follows it: `f()::A::g() const` lost its `const`, `&` or `&&`,
  and a class right after the number, as a parameter or a template argument, had the name
  refused or read as something else.
- **A template argument can be a number of any length.** One of more than twenty digits
  had the name refused, and an `__int128` runs to 39. Clang's `_BitInt` has no limit.
- **The constructor of a class nested in a specialisation has its own name.** Named
  through a back-reference, as a lambda in it does, `Outer<int>::Inner::Inner()` printed
  as `Outer<int>::Inner::Outer()`.
- **An empty pack of values leaves no comma behind.** `std::integer_sequence<int, I...>`
  over no values printed as `std::integer_sequence<int, >`.
- **A type over a pack is expanded however often it comes back.** The third mention of
  `Box<V>...` in a signature printed as `Box<int, char>...`.
- **A pattern that names its pack twice is expanded once per member.** `T (&...)[N]` over
  `int, char` and `1, 2` printed as `int (&) [1, 2], char (&) [1, 2]`.
- **`demangle_type` reads the `typeid` name of a generic lambda.** It was refused for want
  of an argument for its `auto`, as was any lambda in a template conversion operator.
- **A generic lambda held in a variable can be a template argument.** Passing one to
  `std::function` gave names that were refused, and in the gnu style its `auto` could
  print as one of the other arguments.
- **A class named in front of a nested one depends on the template it comes back in.** After
  `std::vector<V>::iterator...` over a pack, `std::vector<V>&...` printed as
  `std::vector<int, char, std::allocator<int, char>>&...`.
- **A constructor template inherited from a base has the right parameter types.** Clang
  gives neither the base nor the constructor a place in the substitution table, and we
  gave it to the constructor, so later parameters printed as the wrong type or the name
  was refused. If the base is no template, `std::thread` say, we also took the
  constructor's arguments for the base's.
- **A template in front of `::` counts with its arguments.** After `C<T>::value` over a
  template template parameter, or a trait that g++ writes a second time as in
  `Is<T>::value && !Is<U>::value`, a later parameter had the wrong type or the name was
  refused.
- **A templated conversion operator keeps its arguments.** `Ref<B>::operator B*<B, 0>()`
  printed as `operator B<B, 0>*()`. One that converts to a `C<U>` with `C` a template
  parameter too was refused, and a lambda inside `operator T*()` printed its `auto*` as
  `auto<int>*`.
- **A trailing requires-clause comes last.** Clang's
  `auto f(T) -> void (*)() requires C<T>` printed as
  `void (*f<int>(int) requires C<int>)()`. The clause is in a `Function`'s new `constraint`
  now rather than its `suffix`, so `signature()` no longer calls a function `&&`-qualified
  for a clause with an `&&` in it.
- **Operands are bracketed as `llvm-cxxfilt` does.** `*fp[0]` and `-fp.m` printed as
  `*(fp[0])` and `-(fp.m)`, `(fp())[0]` as `fp()[0]`, and an assignment to a conditional
  lost the brackets it can't do without: `(a ? b : c) = 3` is not `a ? b : c = 3`. The
  gnu style brackets `::f<N>` and leaves a comma in a list alone, as `c++filt` does.
- **The gnu style has `c++filt`'s spacing in five more places.** `&(v<int>)` for the
  address of a variable template, `operator< <int>` in an expression, `int (* (A::*)())()`
  for a member function that returns a function pointer, `A<B<int>>` where the argument
  pack ends in an empty expansion, and `A<, int>` where it starts with one.
- **Two MSVC names that clang-cl writes are read.** The thunk of an `operator int()` that
  overrides two bases, `??BC@@W3AEHXZ`, and a pointer to a member that is a `const` or
  `volatile` pointer itself, `int *const A::*`.
- **The text filter finds a symbol whatever a listing writes next to it.** A label's
  `_ZN3fooEv:`, a relocation's `_ZN3fooEv-0x4`, gcc's `.-_ZN3fooEv`, LLVM IR's
  `@_ZN3fooEv` and a log's `foo.cpp:12:_ZN3fooEv` came through unread, and the offset in
  `_Z1fv.cold+0x10` was read as part of the suffix. The `demangle` command, which had a
  loop of its own and left every symbol with an offset alone, does what `demangle_text`
  does. Scanning a long word that isn't ASCII no longer takes 100 bytes a character.
- **A chain of code offsets no longer overflows the stack.** The filter called itself again
  for each `+offset` it took off a word, so `_Z` followed by a thousand `+0` raised
  `RecursionError` from `demangle_text`, `demangle_stream` and `find_symbols`, which
  promise not to raise over the text. It takes off one offset, as objdump writes.
- **The playground and the docs work better with a keyboard and a screen reader.** The
  symbol box shows a focus outline again, the signature panel is a description list, the
  syntax tree card has a heading, the header links are a navigation landmark, and the idle
  status pill meets AA contrast in dark mode. Two docs tables have header text, and the
  scheme reference no longer skips heading levels.
- **The tree of a Free Pascal symbol spells what `demangle()` does, whatever the unit is
  called.** `VMT_$for_$$_T` parsed to `virtual method table for.T`: the text in front of
  the unit was found by looking for the unit's name. A variable called `$plus` came back
  as `operator +`.
- **`signature()` gives a variadic function's parameters one by one.** `f<int, char>(int,
  char)`, declared as `f(T...)`, had the single parameter `'int, char'`.
- **`is_ctor_or_dtor` is right for more names.** It was False for `Foo::Foo<int>(int)`,
  `Foo[abi:cxx11]::Foo()`, any constructor of an MSVC class template and D's `this`, and
  True for Rust's `alloc::alloc`, D's `foo.foo()` and a variable called like its namespace.
- **`signature()` splits every name at its last component.** What sits in a local class or
  a lambda had the class in its `base_name`, `'lambda'()::operator()`; an Ada name and
  MSVC's `Foo::operator new` weren't split at all; Rust's `align_of::<f64>` was split
  before its arguments; and a Delphi class's table, `Forms::TForm::`, and the constructor
  of a nameless class had an empty one.
- **A nested requirement outside a requires-clause names its types.** The llvm style
  printed `decltype(requires { requires C<T>; })` in a signature with the `T`, as it does a
  clause, and then `f<long>(T)` for a parameter that refers back to it.
- **A constraint can name the class it is in.** Clang enters a class template twice in the
  substitution table when a constraint inside it writes it, as those on the constructors of
  `std::ranges::subrange` do to keep the class itself out. We entered it once, so a later
  parameter had the wrong type or the name was refused.
- **A variadic template called with an empty pack is read.** A signature that forwards the
  pack, as `decltype(g(static_cast<T&&>(t)...))` does, or folds over `T*` was refused.
- **The gnu style prints the constraints it left out.** That of a constructor template, and
  of a function whose signature calls another one, as in `decltype(g(1), t)`. A constraint
  on the class's own parameter refused a member template called with an empty pack, and
  `sizeof...` of a pack the name doesn't identify was 0.
- **g++ 14's constraints are told from Clang's.** Both write `St14convertible_toIiE` for a
  concept in `std` or in no namespace, and only Clang counts it, so g++'s names had wrong
  types after one: GCC 15's `operator<` for `std::variant` took a `variant<T...> const&`
  and a `variant<T...> const`. A pack in the arguments, as in `St9invocableIJiEE`, is only
  g++'s. Without one the name is read by g++'s numbers where Clang's make less sense of it.
- **The gnu style writes a block as `c++filt` does.** A vendor qualifier on a function or
  an array came after the whole type, `void (int) block_pointer`, which is LLVM's way.
  `c++filt` puts it in the declarator, `void ( block_pointer)(int)`.
- **Blocks and calling conventions are counted as the compilers count them.** Under ARC,
  Clang enters a block in the substitution table and then the `__strong` block, and we
  entered one: the `std::allocator` in a `std::function` holding a block printed as
  `std::allocator<std::allocator>`, or the name was refused. `__stdcall` and Swift's
  `swiftcall` are part of the function type, and we entered two, so the second of two equal
  callbacks lost its `*`. Both references still get the conventions wrong.
- **`pass_object_size` goes with its own parameter.** Clang writes it after the parameter,
  and like both references we gave it to the next one: the fortified `snprintf` in Android
  crash logs had an `unsigned long pass_object_size1`. With no parameter after it, as in
  `strlen`, the name was refused.
- **A lambda in no scope is a type.** `template<class T, auto Tag = []{}> struct Id`
  outside a namespace has a closure with nothing around it, `UlvE_`, and every name with an
  `Id<int>` in it was refused.
- **A target's own types are counted as the compilers count them.** The ABI makes every
  vendor type a substitution candidate, but g++ and Clang enter neither `long double` on
  64-bit PowerPC Linux nor `__bf16`, and enter a fixed-length SVE vector or a streaming
  function once. We went by the ABI, as both references do, and later parameters came out
  wrong: libstdc++'s `std::__floating_to_chars_hex<long double>` took a `char*` and a
  `std::to_chars_result`.
- **Clang's matrix types are read.** `__attribute__((matrix_type(4, 4)))` is the one vendor
  type whose argument list holds more than a type, so a function taking one was refused.
- **Four forms that one compiler writes are read.** g++'s `__real__` and `__imag__`, which
  only c++filt reads, and three of Clang's that no reference reads right: a C++23 subscript
  with no index or several, `decltype(t[i, j])`, a lambda in a function's signature, `$_0`,
  and an address space that depends on a template parameter.
- **Both styles read a scope that g++ counts and Clang doesn't.** After `T::traits::value`
  the llvm style refused some g++ names that the gnu style reads, and the other way round.

### Performance

- **Legacy Rust names are read in one walk.** They were walked once to check the
  components and again to spell them. That is 17% fewer instructions over the legacy
  names of the Rust corpora.
- **`to_dict()` walks a tree once.** It found the shared nodes first and wrote them out
  after. The JSON is the same byte for byte, for 38% fewer instructions over 6,000
  Itanium, Rust and Swift trees.
- **`demangle_labels` reads each name once.** It read a name with `demangle()` and again
  with `signature()` for the short spelling, which already holds the full one; a table
  costs about 19% fewer instructions, and a name listed twice is read once. The new
  `Options.include_short` turns the short spelling off. The IDA, Binary Ninja and Ghidra
  scripts do so when they don't show it, which costs 66% fewer instructions in IDA's
  default comment mode.

## [0.9.9] - 2026-12-17

### Fixed

- **Swift reads an autodiff subset parameters thunk that names the results it thunks
  to.** Upstream added a fourth index subset (`...SUSPSR`), which read as a stray
  `Swift.UnsafeBufferPointer` after the thunk; it prints as ` and results {0}` now, and
  the three-subset form older compilers write still reads. The Swift reference build
  moves to swiftlang/swift `main` @ `6fa144d8`.
- **D nesting is bounded by `max_depth` wherever it occurs.** Only types counted, so
  template instances and array or struct literals nested in a name read as deep as the
  stack allowed, and types stopped at a fixed 200 levels as a `ParseError` whatever
  bound the caller set.
- **`parse()` reads nested Itanium argument packs in linear time.** Each level of g++'s
  older `I...E` pack spelled everything inside it to see whether it was empty, and
  added up its spliced members' widths again, so a 60 KB name of nested packs took
  seconds as a tree and milliseconds as text.
- **g++ 2.x and CodeWarrior names are held to the caller's `max_depth`.** Both stopped
  at a fixed 200 levels instead, as a `ParseError`, whatever bound was set; a name past
  `max_depth` is a `LimitExceeded` now, as in the other schemes.
- **A Swift name nested too deeply to spell is refused as `LimitExceeded`.** The
  printer ran out of stack and said `ParseError` ("not a name this reads"), as if the
  name were malformed. `print_root` and `nodes.build` still answer `""` and `None`.
- **Swift names are held to `max_depth`.** The demangler reads without recursing, so
  nothing short of the stack bounded how deep a name could nest; a caller's lower bound
  was ignored. `print_root` keeps the reference's own 768-level cut-off.
- **An Itanium error names the substitution as the name spells it.** A bad `S0_` was
  reported as `S1_` and `S_` as `S0_`, and the index was printed in decimal rather than
  base 36.
- **An Itanium name cut short raises `TruncatedError`.** Only a few productions did;
  most reported a plain `ParseError` such as `unterminated nested name`, so a caller
  could not tell a name cut by a fixed-width field from a malformed one. The messages
  are unchanged, and the docs now say other schemes raise a plain `ParseError`.
- **`demangle_text` reads a symbol with a code offset after it.** objdump's
  `<_ZN3foo3barEv+0x10>`, a backtrace's `_ZN3foo3barEv+16` and a kernel's
  `f+0x1c/0x40` were one word no scheme reads, so they came through unchanged; only a
  call to a function's first byte was demangled. The `demangle` command too.
- **`parse()` spells a bare Nim type kind as `demangle()` does.** `tyRef__<hash>` and
  its `Marker_` read as `ref` in text but `Ref` as a tree, which kept the kind's own
  capital.
- **A CodeWarrior function whose name starts with `Q` and a digit is read.**
  `Q3Init__Fv` was refused because `Q3` looked like a qualified name's count; it is
  `Q3Init()`, as cwdemangle reads it. `Q23foo3bar__Fv` is still `foo::bar()`.
- **An Itanium back-reference to a bare template reads where clang deduces its
  arguments.** clang 18 writes `decltype(Box<T>{t}, Box{t})` with the second `Box` a
  back-reference to the template itself, and the same in a cast and a `new`; those
  names were refused as naming no type. And a template argument from `std::` let the
  next back-reference skip that check altogether.
- **A Mach-O block's invocation function is numbered by Apple's rules.** `____Z`
  is the Mach-O spelling of a block inside a function, and the function was read by the
  ABI's numbering rather than the one its `__Z` would get, so a lambda's parameters
  could read one back-reference off. And `parse_type` now reads a bare type again under
  the other rules as `parse` does: GCC 12's `typeid` name of a lambda in a variable was
  refused.
- **An x64 C++/CLI variable that is a `pin_ptr` or `cli::array` reads.** Its `E`
  (`__ptr64`) was refused because nothing visible was pointed at, so `?x@@3PE$01AHEA`
  did not read. dbghelp reads it as `cli::array<int>^`, dropping every qualifier after
  it as it does inside one, and the variable's `const` or `volatile` is dropped the
  same way now.

## [0.9.8] - 2026-12-15

### Fixed

- **g++ 2.x argument lists and repeats are bounded while they are read.** An `n<count>`
  repeat copied the argument before it without charging the copy, an `N` repeat was
  charged for the type as written rather than as spelled, and each argument, and each
  `unsigned`, `signed` or `__complex` of a run, was added by copying everything read so
  far. A short name could take seconds.
- **A long run of Delphi closure markers or length digits reads in linear time.** Each
  `__closure` was appended by copying the whole spelling so far, and a length prefix was
  summed into an integer as long as its digits.
- **Detecting a Free Pascal name no longer reads it past `max_input`.** Detection is
  the whole parse, and ran before the length was checked. Such a name is not claimed,
  and `parse_pascal_symbol` takes `limits` and refuses one with `LimitExceeded`.
- **`swift.elf_image` reads a hostile file in time and memory proportional to it.**
  Each relocation was looked up in every segment, each slot an import fills held its own
  copy of the import's name, and so did each descriptor symbol, so a file under 1 MB
  could take seconds or over a gigabyte. Slots are found by bisection, a name is read
  once, and a file whose symbol tables or names add up to more than twice its size is
  refused as `MalformedImage`, which is a `DemanglingError` now as well as a
  `ValueError`.
- **Three exported readers no longer leak an exception that is not theirs.** D's
  `parse_d_symbol` let a `RecursionError` out of deeply nested template instances, Go's
  `escape_path` a `UnicodeEncodeError` on a lone surrogate, and Swift's `scan` a
  `ValueError` on a blob cut off inside a symbolic reference. The first two raise a
  `DemanglingError` now, and `scan` stops there as `end_of_name` does.
- **Resolving a Swift name's references costs no more than the name is long.**
  `ContextResolver` walked a parent chain to its end however long the image made it, and
  each reference's fragment was read whatever its size, so a 64 KB name could buy
  thirteen thousand walks of a whole image. A chain deeper than `max_depth` is declined,
  a name's fragments may add up to 64 KB, and an `Image` with more than a few segments
  indexes them.
- **Swift reads `@once` on non-escaping functions and autoclosures, and value
  conversion thunks.** Upstream moved the `O`/`Oo` marker onto the function type, so
  `$syyXEO` is `@once () -> ()` now, and added `TTv` for value conversion thunks; both
  came back unchanged. An autodiff subset parameters thunk with a generic signature
  prints it as a trailing ` with <...>`, as upstream does now. The Swift reference build
  moves to swiftlang/swift `main` @ `f8330a5a`, and `swift-upstream.txt` takes the ten
  new vectors: 548 / 548.
- **Legacy Rust names spell `..` as `::` after the last escape too.** A component with
  no `$` left, like `EXAMPLE..__getit..__KEY` in a thread-local's Mach-O name, kept its
  dots, where rustc-demangle writes `EXAMPLE::__getit::__KEY`.

## [0.9.7] - 2026-12-09

### Fixed

- **MSVC function types nested in parameter lists are bounded.** Each level spelled
  a back-referenced parameter again to measure it, so a short name could spell the same
  large type hundreds of times. What a name spells along the way is counted now.
- **Delphi template value arguments can't make a name take seconds.** Each one spells
  a type, rebuilding the whole output a few times, and then cuts it away again, so the
  output bound never stopped the work. What the buffer copies is counted now.
- **An Itanium member pointer whose class and type are both packs expands them in
  step.** It was spelled for every pair, so a pack of a few thousand took seconds and
  hundreds of MiB before the expansion kept only the matching pairs.
- **The Objective-C reader keeps to its bounds.** A block nested past `max_depth`
  is refused instead of running out of stack, a block length in non-ASCII digits is
  refused instead of raising `ValueError`, `detect` no longer scans an Apple method name
  past `max_input`, and `parse_objc_symbol` and `gnu_method_readings` take `limits`.
- **Detecting a Nim name no longer reads it past `max_input`.** Detection is the whole
  parse, and ran before the length was checked. Such a name is not claimed.
- **`parse_go_symbol`, `unescape_path`, `demangle_ada` and `parse_jni_symbol` keep to
  `max_input`.** Only the plugins that call them checked it, so a direct caller could
  hand them a name of any length. Each takes `limits` now.
- **A scheme's own exported readers raise only `DemanglingError`.** `parse_d_symbol`,
  `parse_jni_symbol`, `demangle_ada` and the others refused a name with their scheme's
  private `DemangleFailure`, which is now a `DemanglingError` (through the new
  `ReadError`), and `parse_d_symbol` let its budget's own exception out too.
- **`signature()` reads an MSVC label after a long run of `<` or `>` in linear time.**
  Each one walked back over the whole run to see whether it ended an operator's name.
- **`demangle_symbol` and `demangle_old_symbol` return None for a Swift 3 name nested
  past the interpreter's stack,** as they do for any other name they cannot read. The
  `RecursionError` escaped them; `demangle()` and the strict calls already reported it.
- **Two Itanium shapes are bounded while they are read.** A recorded type that names a
  template parameter is read again under each later argument's scope, and that is now
  charged to the re-reading budget. Binding a pack while building a tree no longer
  spells the whole pack once per member of an expansion to see whether it is empty.
- **A Swift type shared by many declarations is searched for opaque return types
  once.** Once a name held one, every later declaration walked its whole type again,
  so a large type shared through substitutions cost its size per declaration.
- **Rust back references are held to the re-reading budget when spelling text too.**
  The spelling memo is keyed by `for<>` depth, so a name nesting binders read the same
  long impl path once per level. Only building a tree was bounded. The budget is now
  four times `max_output`, down from sixteen; the busiest real names use a fifteenth of
  `max_output`.
- **Two D shapes are bounded while they are read.** A qualified name is held to
  `max_output` as its components are read, since an identifier back reference repeats
  an identifier of any length for five bytes, and a symbol template argument's length
  no longer converts every prefix of a long digit run to find where it ends.
- **Two g++ 2.x shapes are bounded while they are read.** Each component of a qualified
  name remembered a copy of the name so far, which is quadratic memory and is now
  charged to the repeated-text budget, and each `const`/`volatile` of a run was
  prepended to the declarator on its own.
- **A long run of Delphi `const`/`volatile` codes reads in linear time.** Each code was
  appended by copying the whole spelling so far.
- **A Free Pascal interface wrapper naming another wrapper is no longer read
  recursively.** Each level recursed once, so a deep enough name ran out of stack in
  `detect()`. The inner wrapper is now left as written.
- **`demangle.schemes.go.unescape_path` raises `ParseError`, not `ValueError`,** on a
  malformed escape, and refuses an escape that decodes to a control character.
- **The bytes calls refuse a C1 control byte that is not UTF-8.** It is decoded to a
  lone surrogate and encoded back to the same byte on the way out, and the output check
  only knew the decoded C1 characters.
- **`signature()` and `parse()` find a D symbol's path again when it holds a template
  instance or a nested function.** The path was taken to end at the first `(`, so
  `std.stdio.writeln!(immutable(char)[]).writeln` came back as `std.stdio.writeln!`
  with the template argument as its parameter list, and a template argument holding a
  `.` was split into path components. The parser now hands over the components it
  read. A third of the D corpus reads differently through `signature()`; `demangle()`
  output is unchanged.
- **`Limits` refuses `True` and `False` as bounds.** A `bool` is an `int` to Python, so
  `Limits(max_depth=True)` was taken as a depth of one.
- **Detecting a JNI name no longer reads it past `max_input`.** Each candidate
  separator decodes the whole name, so a twelve-million-character `Java_` name took
  nearly four seconds before the parse refused it for its length. Such a name is now
  claimed unread, as Objective-C methods are.
- **A D name's Mach-O underscore counts towards `max_input`.** It came off before the
  length was checked, so `__D...` names one character over the bound were read.
- **Digits in other scripts are no longer read as numbers** in an Itanium block
  invocation's index, an Ada overload suffix or a D anonymous scope. Python's `\d`
  matches any Unicode digit, so `___Z1fv_block_invoke_٢` read as block 2 where the
  references refuse it.
- **A Go symbol's package no longer ends inside an instantiation's brackets.**
  `example.com/pkg[a.b]` was read as package `example.com/pkg[a` and name `b]`. As in
  `debug/gosym`, a `.` between the first `[` and the last `]` is not the separator.

## [0.9.6] - 2026-12-05

### Added

- **C++/CLI names with `$$F`, `$$H` or `$$Q` after the name now read.** A mixed-mode
  binary marks a function's managed twin with `$$F` and per-appdomain data with `$$Q`
  (`?endl@std@@$$FYAAAV?$basic_ostream@...`, out of Backdoor.MSIL.Tyupkin); these were
  refused, as `llvm-undname` refuses them. dbghelp prints nothing for them, nor for
  `$$H`, `$$L` and `$$M`, and reads the rest as it would without, so they now read that way.
- **C++/CLI handles, tracking references, `pin_ptr` and `cli::array` now read.**
  `P$AAVObject@System@@` is `class System::Object ^`, `A$AAH` is `int %` and `P$01AH` is
  `cli::array<int>^`, as dbghelp reads them; `llvm-undname` refuses all four.

### Fixed

- **A D name can no longer take minutes to refuse.** A function type after a path
  component is either that component's scope or a parameter's type, and each reading
  tried both again under it: a few hundred bytes nested that way cost 2**n readings, and
  a long run of digits made each one slower, so 54,000 characters ran for minutes. A
  function type that turned out not to be a scope is now remembered as such, and digits
  and back-reference distances stop being read once they are too long to mean anything.
  Output is unchanged over 1.09 million names.
- **Detecting an Objective-C method no longer reads a name past `max_input`.** Detection
  doesn't know the caller's limits, and reading a GNU-runtime method scans the rest of
  the name once for each of up to 64 separators, so a million characters took ten
  seconds. Such a name is now claimed unread and refused by the parse under the caller's
  own limit. Output is unchanged over 1.09 million names.
- **A g++ 2.x name can no longer grow to gigabytes or hang.** A squangled `B`, a `K`, a
  template argument or a `T`/`N` type back-reference copies or re-reads something the
  name remembered, and nothing counted how much: nine `B`s per qualified name grew the
  text ninefold per name, and a `T` inside a remembered type re-read it twice per level,
  so a couple of hundred bytes reached 2 GB or ran without end. Copies are now charged
  against 256K characters per name. Output is unchanged over 1.06 million names.
- **A short Swift name can no longer take minutes or hundreds of megabytes.**
  Substitutions share nodes, and the walk that ties an opaque return type to its
  declaration followed every path through them: 70 bytes was 2048**4 paths. It now
  visits each node once. Repeat counts like `S2048i` were capped one at a time but not
  in total, so ten thousand of them pushed twenty million references; a name may now
  push 65,536. And a generic signature looked up each parameter's markers by scanning
  all of them, so thousands of parameters took 40 seconds; they are indexed once.
  Output is unchanged over 1.09 million names.
- **A Delphi name can no longer run for minutes.** `t1` repeats an earlier argument, and
  the output bound was only checked once the whole list was spelled, so 56 KB repeating
  a 6,000-character argument ran past two minutes. It is now checked after each
  argument. Output is unchanged over 1.09 million names.
- **An MSVC vftable name can no longer build half a gigabyte.** Each base after `6B`
  may be a back-reference to an earlier name, and the list was never held to the output
  bound: 62 KB of them parsed into a node of 480 million characters. Each base is now
  charged as it is read. Output is unchanged over 1.09 million names.
- **An Itanium name can no longer take hundreds of megabytes to refuse.** A substitution
  or a template parameter standing for a nested name's scope was expanded without being
  charged, so repeating a long one through `NS_…E` or `NT_…E` built up to a gigabyte
  before the output bound noticed. Both are now charged like every other expansion. A
  `_block_invoke` name also returned before the output check every other name passes,
  so a short one could spell 180K characters; it now gets the same check. Output is
  unchanged over 1.09 million names.
- **Parsing a Rust v0 name into a tree can no longer hang.** Printing remembers what
  each back-reference spells, but building a tree reads the target again for every `B`,
  so 64 KB of them ran for minutes. What back-references re-read is now held to 16
  times the output bound. Output is unchanged over 1.09 million names.
- **A D name of 8 KB can no longer take 500 MB to refuse.** A type back-reference is
  remembered per `Q`, so each one spells its target afresh; each spelling was held to
  `max_output` but not their total, and 2,000 references to a 61K tuple type built half
  a gigabyte. What they spell is now bounded to 16 times `max_output` in all. Output is
  unchanged over 1.09 million names.
- **A Swift name with a constant-propagated payload no longer takes seconds.** The
  payload is a whole mangled name, demangled wherever its node is printed, and a repeat
  count can print one node hundreds of times: 400 uses of a 55K payload took 13
  seconds. Each payload is now spelled once per name. Output is unchanged over 1.09
  million names.
- **A long g++ 2.x virtual table name no longer takes seconds.** Each component of
  `_vt$…` searched the rest of the name for the next `$` or `.`, so 30,000 components
  took half a minute. The next marker is now found again only once it has been passed.
  Output is unchanged over 1.09 million names.
- **Demangled output can no longer carry C1 controls or bidirectional overrides.** The
  check that refuses a spelling with a control character covered only ASCII ones, so a
  name could decode `\x9b` (a terminal's CSI) or U+202E from plain ASCII through Go and
  JNI escapes, Nim, Rust and Swift punycode or a g++ 2.x character argument. The check
  now covers U+0080 to U+009F and the embedding, override and isolate characters
  (U+202A to U+202E, U+2066 to U+2069). Itanium string literals print those as `\x`
  escapes, as they do the ASCII ones. Output is unchanged over 1.09 million names.

## [0.9.5] - 2026-12-02

### Performance

- **Seven schemes no longer read each name twice.** g++ 2.x, CodeWarrior, Ada, Delphi,
  Free Pascal, Nim and Objective-C have no prefix to go by, so `detect` claims a name by
  reading all of it, and `parse` then read it again. The reading `detect` made is now
  handed to the `parse` that follows it. Over each scheme's corpus that is 37 to 43%
  fewer instructions a name (CodeWarrior 14%) and, cold, g++ 2.x 57 to 38 us a name,
  Delphi 26 to 17, Ada 25 to 16, Objective-C 11 to 8, Nim 12 to 7 and Free Pascal 9 to
  7. Output is unchanged over 1.37 million names.
- D names read about 16% faster cold (d-real-world.txt: 60 to 50 us a name). An
  identifier is checked with one regular expression rather than character by character,
  and a path component that cannot open a function type is turned away before anything
  is saved to put back. Output is unchanged.

## [0.9.4] - 2026-11-19

### Fixed

- **A short Swift name can no longer build a hundred megabytes before it is refused.** A
  substitution can be repeated two thousand times and each level of nesting multiplies
  that, so a 50-character name spelled out to 100 million characters, and took eight
  seconds, before `max_output` was looked at. The bound now stops the spelling as it is
  written. A name may also copy at most four million characters out of its word table,
  where 40,000 characters used to ask for 400 MB.
- **An MSVC name's back-references are counted as they are read.** A digit stands for a
  whole earlier name or parameter, and the scopes and parameters were only measured one
  at a time, so 60,000 characters of `?f@AAA...@111...@YAXXZ` took three gigabytes to
  refuse. It now takes a few megabytes.
- **An Itanium name's back-references are counted in all.** `S_` and `T_` stand for a
  type of any size, each type was held to `max_output` by itself, and a parameter list
  or an argument list of them was only measured after it had been joined: 12,000
  characters took 780 MB to refuse. What a name's back-references stand for is now
  capped at sixteen times `max_output`, twice over what any of 394,000 real names needs
  relative to its own output.
- **A Rust v0 name full of back-references to one const is read in linear time.** Each
  one scanned the const's digits again a character at a time, so 62,000 characters took
  nine seconds. It now takes a few hundredths.
- **Detecting a JNI name no longer goes quadratic on a long one.** Every `__` was tried
  as the signature separator, decoding the whole name each time, before any length
  limit applied: 1.2 million characters took a minute. The tries are now rationed by
  the name's length.
- **`elf_image()` and `macho_image()` refuse a file whose segments cover it many times
  over.** Each segment is copied, and a 218 KB ELF with four thousand program headers
  that each name the whole file took 1.7 GB. Segments that add up to more than twice
  the file are now a `MalformedImage`.
- **A control character that only appears once a name is decoded no longer reaches the
  output.** 0.9.3 refused a name that held one and would spell it. Go's `%1b`, JNI's
  `_0001b` and a Swift punycoded identifier decode to one from clean text, so
  `go:main.f%1b%5b31mX` still came back with an escape sequence in it. Every spelling is
  now checked, `demangle_type()`'s and `demangle_symbolic()`'s included.
- **`demangle --strict` writes a name's control characters as escapes in its
  complaint.** The error already did; the name in front of it was written raw, so a
  name could set the terminal's title or clear the screen from standard error.
- **The cache no longer keeps an entry bigger than it is allowed to be.** A name refused
  for its length was cached all the same, and one entry could be any size: a 30 MB name
  stayed held at 240 MB against a budget of 96. A name over `max_input` is not cached,
  and neither is any entry heavier than half the budget.
- **D names keep the caller's limits.** `_Dmain` was answered before `max_input` and
  `max_output` were looked at, and `max_depth` never reached the parser, so
  `Limits(max_depth=8)` read a type nested two hundred deep. A run of type qualifiers
  is also joined once: sixty thousand of them took seconds, each wrapping the whole
  spelling again.

## [0.9.3] - 2026-11-19

### Fixed

- **An ELF version suffix no longer slips past `max_input` and `max_output`.** The suffix
  is cut off before the name is parsed and was added back without being counted, so
  `_Z1fv@` followed by a megabyte of anything came back a megabyte long. The bounds now
  cover the whole symbol and what is rendered for it.
- **A control character in a name no longer reaches the output.** An Itanium or Rust
  name with an escape sequence in a version suffix, a clone suffix or an identifier was
  spelled with it, where MSVC and Swift names were already refused. `demangle()` now
  hands such a name back unchanged and `demangle_strict()` raises `ParseError`.

## [0.9.2] - 2026-11-18

### Fixed

- **A short MSVC name can no longer take minutes.** A dynamic initialiser nested in
  another was read twice at each level, so twenty of them in a 540-character name took ten
  seconds and every further one doubled it. It now takes milliseconds.
- **A short g++ 2.x name can no longer hang `demangle()` or run it out of memory.**
  `f__FiN99999999_0` repeats an argument a hundred million times and `H999999999_`
  claims as many template arguments, and both are read by detection without being asked
  for. A name now gets 16,384 arguments in all, and a template can't claim more arguments
  than it has characters left.

## [0.9.1] - 2026-11-18

### Changed

- **A Rust name behind a PE import thunk reads as Rust.** `__imp__ZN...17h<hash>E` was
  read as C++, the way llvm-cxxfilt reads it, which kept the hash and left escapes like
  `$LT$` in. It is now `import thunk for` plus the same spelling the name gets on its
  own, and v0 names behind the prefix are read too. Windows-gnu Rust binaries are full
  of these: one RustyStealer sample has 686.

### Fixed

- **Objective-C++ names with `id<P>` or `Class<P>` read every later back-reference
  right.** Under protocols clang writes `id` and `Class` as builtins, which take no
  substitution entry, and they were given one, so `_Z1pPU11objcproto1P11objc_objectS0_`
  came out `p(id<P>, objc_object<P>)` instead of `p(id<P>, id<P>)`, and some names were
  refused. llvm-cxxfilt and GNU c++filt have the same bug. Found in the symbol table of
  the SeaFlower macOS sample.
- **Swift reads the `Md` demangling cache variable.** Upstream's mangler now writes
  `$s4main5KlassCACYTcMd` where it wrote `...MD`, and the name came back unchanged. Both
  spellings read, and so does the new `MR` (`mangled name ref for type metadata for`).
  The Swift reference build moves to swiftlang/swift `main` @ `251fbaad`, and
  `swift-upstream.txt` takes the edited row and three `MnTwa` vectors: 538 / 538.

## [0.9.0] - 2026-11-14

### Changed

- **The playground runs on Pyodide 0.29.5** (Python 3.13), up from 0.26.4, in a module
  worker. The page downloads 1.5 MB less to start, and a build removes runtime files the
  pin no longer names, so an old release's loader is never served next to the new one.
- **`Spelling()` takes only `left` and `right`.** `is_function`, `is_array`, `ref_kind`
  and `members` come from the class now, through private subclasses the builder picks,
  so a plain name costs two attribute stores rather than six and Itanium runs about 2%
  fewer instructions. Code that passed those keywords should call `SPELLING_BUILDER`'s
  methods instead.

### Performance

- **Itanium names read about twice as fast on CPython.** The wheels for Linux, macOS
  and Windows on CPython 3.11 to 3.14 now carry the reader, the spelling builder and the
  Itanium parser compiled with mypyc, from the same source: 19 us a name cold over the
  libstdc++ and real-world corpora, against 40 for 0.6.0 and for the pure code. The
  output is the same byte for byte. PyPy, free-threaded builds, other platforms and
  `--no-binary` installs get the pure wheel, which is unchanged.
- **The playground reads its first name about half a second sooner.** A site built on
  Python 3.13, the runtime's own, ships the package as bytecode, so the browser no longer
  compiles it on every visit.

## [0.8.0] - 2026-11-13

### Changed

- **`LimitExceeded` is no longer a `ParseError`.** It derives from `DemanglingError`
  directly, so `except ParseError` stops taking "too large to read under these limits"
  for "malformed". Code that caught `ParseError` to cover both should catch
  `DemanglingError`. It has no `position` any more; it never had one to give.
- **`demangle_all()` refuses a single name.** A `str` is an iterable of `str`, so
  `demangle_all("_Z1fv")` came back as `['_', 'Z', '1', 'f', 'v']`. One `str` or bytes
  object is a `TypeError` now.
- **`demangle_text()` and `find_symbols()` say what was wrong with a `text` that is not
  a `str`.** It was a `TypeError` out of `re`, and `find_symbols()` raised it at the
  first `next()` rather than at the call.

### Added

- **`Node.find()` takes a node class** as well as a `kind` string: `tree.find(Name)`
  yields `Name` nodes, subclasses included, and a type checker then knows their fields.
- **`CacheStats`**, the `TypedDict` that `cache_stats()` returns, in place of
  `dict[str, Any]`.
- **Annotations on the rest of the core**: the node constructors, `Reader`, the registry
  and the fields of `LanguagePlugin` and `Style`, so a scheme written against them is
  type-checked. `DemanglingError` declares the `mangled` every subclass sets.

### Performance

- MSVC names read about 1.4x faster cold over a symbol table (msvc-boost.txt: 64 to
  46 us a name). The template instantiations a name spells out are remembered across
  names now, not just within one, so a table that writes out the same
  `std::basic_string<...>` thousands of times reads it once. The memo is bounded at
  about 8M characters and `cache_clear()` empties it. Output is unchanged.
- Swift names read about 8% faster cold (swift-real-world.txt: 53 to 49 us a name, 17%
  fewer instructions). Identifiers are split into words by a regular expression rather
  than a loop over characters, and the commonest productions, nominal types, tuples and
  function types, pop the stack directly instead of through helpers. Output is
  unchanged.

## [0.7.1] - 2026-11-12

### Fixed

- **A name nested past the interpreter's stack is a `LimitExceeded` on PyPy too.** On
  PyPy the `RecursionError` can overflow the stack a second time while it unwinds, and
  PyPy then raises `TypeError("couldn't record exception context ...")` in its place.
  `demangle_strict()`, `parse()` and `demangle_type()` reported that as
  `ParseError: ... parser failed`; they now report the recursion bound it stands for, as
  they do on CPython, which is unaffected.
- **The MSVC parser no longer runs PyPy's stack out.** A name nested thousands of levels
  deep through nested symbols or local scopes, read under `RELAXED_LIMITS`, could abort
  the PyPy process outright ("Fatal Python error: Aborted"), which no `except` can catch.
  On PyPy it now asks the interpreter at each new depth whether its stack is nearly
  full, and stops there with the same `LimitExceeded("recursion depth")`. CPython makes
  no extra call.
- **`style()` and `Limits` refuse values no parser can use.** `style("llvm", msvc=False)`
  and `Limits(max_depth="64")` were accepted, and every name then failed inside the
  parser, which `demangle()` reports by handing the name back: the whole table came back
  unread with no error. Both are a `ValueError` now, as is an options object for a scheme
  that takes none. A misspelt option, `msvc={"caling_convention": False}`, was a
  `TypeError` from `dataclasses.replace`; it is the `ValueError` `style()` documents, and
  names the scheme's options. Code that caught `TypeError` there has to catch
  `ValueError` now.

### Changed

- **The API reference shows types.** Signatures on the site carry their annotations and
  return types, the Public API page's contents list the functions rather than the
  modules they live in, and the navigation is grouped into guide, reference,
  conformance and development.
- **The rest of the public surface is annotated.** `Node`'s methods, the exceptions'
  constructors, `register_language`, `register_style`, `load_plugins` and
  `demangle_stream` had no annotations, so `parse(name).spell()` or `error.position`
  reached a caller's type checker as `Unknown`. `walk()`, `find()` and `children()`
  yield `Any`: which fields a node has depends on its `kind`.
- **The README is a page, not the manual.** What the library does, how to install it, a
  quick start and where to read on; the tour of every entry point and the command line
  moved, nearly word for word, to a new [Using the library](https://r0ny123.github.io/demangle/usage/)
  page. The two playground descriptions, `docs/playground.md` and `playground/README.md`,
  said the same thing twice; the page keeps what the playground does and the folder's
  README what its files are and how to run it.
- **Every `>>>` example on every page is run.** `tests/test_docs.py` runs them with
  `doctest`, page by page, where before only a hand-kept list of the README's outputs was
  checked and the other pages' examples were only compiled.

### Removed

- **The October audit and performance-pass reports**, `AUDIT.md` and
  `benchmarks/performance.md`, with the paired before-and-after scripts and result files
  they cited (`benchmarks/audit_*.py`, `benchmarks/bench_playground_bridge.py` and
  `benchmarks/results/`). Each compared against one fixed older revision, so none
  measures anything today; what they found is in the 0.5.2 and later entries below.
  `bench.py`, `compare.py`, `end_to_end.py` and `bench_playground_browser.py` stay, and
  CONTRIBUTING.md now says what the last two are for.
- **The second copy of the playground archive** under `docs/assets/`, and the worker's
  fallback to it. The playground has loaded `playground/assets/demangle.zip` since it
  became a page of its own.

### Security

- **CI and the release build install every tool by hash, from files in the repository.**
  The workflows ran `pip install --upgrade pip uv`, resolved the test, lint and docs
  dependencies afresh on each run and, in the job that builds what is published, installed
  the newest `build`, `twine` and `hatchling` with everything those depend on: a hijacked
  release of any of them would have run there within the hour, and could have changed the
  wheel before it was signed. uv is now pinned by hash in `tools/uv-requirements.txt`,
  everything else is installed from `uv.lock` with `--require-hashes`
  (`tools/ci-install.sh`), hatchling is locked there too as a `build` dependency group,
  and distributions are built without isolation and without a network. The release job
  no longer installs twine; CI runs `twine check` on every commit instead. Dependabot
  now updates `uv.lock` and the files under `tools/`, and waits a week before proposing a
  release. `SECURITY.md` says how a release is built and how to check one.
- **The documentation site and the playground load nothing from a third party.** The
  playground took its Pyodide runtime from jsDelivr, in a worker where a script cannot
  carry an integrity hash, every page took a stylesheet from Google Fonts, and the home
  page took badge images from shields.io. The site now serves Pyodide itself:
  `docs/hooks.py` fetches the five runtime files when the site is built and refuses any
  whose SHA-256 is not the pinned one. The theme uses the system's fonts and the home
  page leaves the badges out. A browser test starts the real runtime and fails if any
  request leaves the site, and another reads every built page for a script, stylesheet,
  image or frame from another host.

## [0.7.0] - 2026-11-12

### Fixed

- **The IDA, Binary Ninja and Ghidra scripts read Mach-O names without their leading
  underscore.** Mach-O puts one underscore in front of every symbol, and the tools keep
  it, so Nim's `_area__mymod_u10` came out as `mymod._area`, JNI's `_Java_...` was not
  read, and Free Pascal, Ada and GCC 2 names were read with the underscore as part of the
  name. On a Mach-O file a name is now read without it, except where C++, Swift, Rust, D
  or Objective-C reads it as it stands (`__Z`, `_$s`, `__D`, ...), which those schemes do
  already and which keeps Apple's C++ rules. `demangle_labels.Options` has a
  `leading_underscore` field for it, and each script a `LEADING_UNDERSCORE` setting that
  overrides the file type. Checked in IDA 9.5, Binary Ninja 6.0 and Ghidra 12.2 on a
  Mach-O arm64 dylib.
- **The Binary Ninja plugin leaves alone an address holding several user symbols.**
  Binary Ninja's DWARF import defines a user symbol for each function the linker
  discarded, all at the image base beside `__elf_header`. With
  `ONLY_LEFT_MANGLED = False` on a Rust program the plugin relabelled one of them, which
  dropped `__elf_header`, and Undo did not bring it back. Such an address is now skipped
  and counted in the summary line. Found running the plugin live in Binary Ninja 6.0 on
  Linux; the IDA script was run live in IDA 9.5, through idalib and `idat -S`, with
  nothing to fix. Both were then run from their windows, the Plugins menu of Binary Ninja
  6.0.10905 and File > Script file in IDA 9.5, with Cancel, Undo and Redo behaving as
  documented.
- **An MSVC name holding `_$$_` or a `/` is no longer read as Free Pascal or Go.**
  `?A_$$_B@@3HA` read as a Free Pascal routine `B@@3HA` in a unit `?A`, where it is
  MSVC's `int A_$$_B`, and an MSVC string literal with a `/` in it was claimed by Go and
  left as it was. Neither scheme writes a name opening `?`.
- **Swift follows upstream's renames (weekly drift report #70).** The called-once
  function conventions are `@once` (`XO`) and `@callable(once)` (`XOo`), where they were
  `@called(exactlyOnce)` and `@called(atMostOnce)`, and `Twa` after a type metadata
  accessor reads as `back deployment copy of type metadata accessor for ...`, where it
  was refused. The Swift reference build moves to swiftlang/swift `main` @ `4f010677`
  (2026-11-12), which reproduces the corpora: 531 / 531, 217 / 217, 71 / 71. Rust's
  `#[rustc_splat]` is not followed yet: it is on rustc-demangle's `main` only, and the
  released 0.1.28 that the reference builds still prints `#[splat]`.
- **MSVC: a conversion operator used as an alias template's argument is declined
  cleanly.** `?f@@YAXV?$A@$$Y?$?BH@@@@V?$A@$$Y?$?BH@@@@@Z` failed on an internal
  `ValueError`, because the placeholder for a conversion operator's name and the mark
  for a function type's calling convention shared a delimiter. They are now distinct,
  and the name is refused as `llvm-undname` refuses it.
- **Swift reads a propagated `@differentiable` function argument.** A function
  signature specialization parameter `a` (`...Tf1na_n`) carries the original function
  and its JVP and VJP, each as a name and a type, and prints as `[Differentiable
  Function Propagated, Components : [...]]`; it was refused. That was the last vector of
  the drift report this library did not read. `swift-upstream.txt` now holds it and the
  three `Twa` rows: 535 / 535 against the reference build at `4f010677`.
- Playground navigation, presets, and cards share centered page gutters and a bounded
  content width. Inner padding, control sizing, and responsive option rows stay aligned
  on desktop, narrow screens, and with enlarged text; overflow is contained locally.
- Release recovery resumes publishing when a tag and release already exist. Active
  or successful publishing runs are preserved; failed runs retry only failed jobs.
- Playground theme settings no longer prevent startup when browser storage is blocked.
  The theme toggle follows the system preference until the user selects a theme.
- Automatic and manual release runs require successful push CI for the commit being tagged.

### Added

- Playground batch results preserve line order and blank lines, show individual errors,
  cache duplicate symbols, and support copying or downloading the selected output view.
- Share links restore batch mode and validate options, with a size limit and explicit
  clipboard feedback. Result states distinguish unrecognized, invalid, and unchanged
  symbols; keyboard focus and live announcements cover batch controls and results.
- A release-preparation command updates package and citation versions, release notes,
  and comparison links together, with metadata checks and rollback on failure.
- Browser checks for theme persistence, keyboard shortcuts, and stalled-worker recovery.
- IDA Pro, Binary Ninja and Ghidra scripts that label the symbols each tool leaves
  mangled, in `integrations/`, with a "Disassembler integrations" page. They stay out of
  the wheel.
- `benchmarks/compare.py` and a "Comparison with other demanglers" page that measure this
  package against LLVM's demangler, `cpp-demangle`, `itanium_demangler` and the `c++filt`
  tools on the same names.
- The weekly upstream drift job also reads every checked-in corpus with the newest LLVM,
  through `llvm-demangle-fxti` pinned by hash, in a job that holds no token
  (`tools/llvm_oracle.py`; `tools/upstream_drift.py --source llvm-*`, `--llvm-version`,
  `--require-llvm` and `--no-llvm`).

### Changed

- An MSVC name nested deep enough to reach Python's own recursion limit before
  `max_depth` can now be read, where 0.6.0 reported `LimitExceeded`. `max_depth` itself is
  unchanged.

### Performance

- MSVC names read about 7% faster cold, Swift names about 5% and Delphi names about
  12%. Go, Nim and Free Pascal are asked about a name before these schemes, and the
  `$`, `__` and `/` they look for are in most such names. Nim and Free Pascal names
  open with a letter or `_`, which both now declare as their first characters, and Go's
  `detect` turns away a name opening `?` or `$` before looking for a path: no import
  path holds either, and Go's own `$` constants were never claimed. Output over every
  corpus is unchanged.
- Swift names read about 1.3 times as fast cold: identifiers are split into words only
  when a substitution needs them, and the commonest parser and printer steps make about
  40% fewer calls.
- Template-heavy MSVC names read about 1.5 times as fast cold: each template
  instantiation is read once per name, and the control-character scan runs once.

## [0.6.0] - 2026-10-11

### Fixed

- Preserve playground input and selected settings while its runtime loads. Scheme
  selectors and output controls stay inside their columns on narrow screens and with
  enlarged text. AST references reveal collapsed ancestors and support keyboard use.

### Added

- MSVC C++20 three-way comparison (`operator<=>`) and ARM64e pointer authentication
  qualifiers, including their structured AST representation.
- Swift inverse conformance to `~Deinitable`, with module-name display options respected.
- A standalone browser playground with theme switching and keyboard shortcuts.
- Shareable playground links and the loaded library version, runtime retry controls,
  and browser regression tests including a real Pyodide smoke test in CI.
- Bounded Swift and cross-scheme signature benchmarks with successful-work checks.

### Performance

- Run playground parsing in a worker and derive signature and AST data from one parse.
  Output view changes reuse the result; AST expansion is lazy and paged with a display
  budget while raw JSON remains complete.
- Deliver a deterministic, zipimportable source archive instead of a synthetic wheel
  and duplicate base64 bundle.

## [0.5.2] - 2026-10-10

### Fixed

- **Bounds enforcement on hostile and malformed inputs.** Large invalid decimal
  lengths in Rust legacy symbols (e.g. 60,000 digits) are checked and refused early,
  preventing denial-of-service in integer parsing. Swift Unicode identifier lengths
  correctly distinguish UTF-8 byte counts from scalar counts, preventing index
  out-of-range errors on non-ASCII identifiers. Undersized ELF64 headers and symbol
  table entries in Swift binaries are validated against minimum structure sizes.
- **Objective-C syntax and separator scanning.** Selectors require complete colons
  (`-[Foo take:other]`), and category and selector/type splitting matches components
  in linear time, eliminating quadratic rescan loops across long underscore-separated
  names.
- **Empty-name argument validation.** `demangle("")` validates configuration
  parameters (`language`, `style`, `limits`) before returning, consistently raising
  `ValueError` on invalid options rather than silently returning an empty string.
- **CLI stream filter suppression.** The stream filter preserves metadata annotations
  (such as Java `@Override` and ELF symbol version markers like `@@GLIBC`) instead of
  rewriting them when filtering text input.
- **Forced plugin error handling.** A language plugin raising an unexpected error
  when explicitly forced via `language=` is chained as a `ParseError` rather than
  leaking internal operational errors.
- **AST structure and limit calculations.** Normalized `__slots__` handling preserves
  payload attributes across custom AST node subclasses. Output bounds calculations
  track template pack expansions and clone labels against `Limits.max_output`.

### Performance

- **AST serialization is 46% faster.** Serialization and dictionary export eliminate
  redundant intermediate allocations, reducing serialization time on 5,913 libstdc++
  ASTs from 120 ms to 89 ms.
- **Cold demangling call overhead reduced by 20%.** Reduced 712,594 internal Python
  calls across the cold benchmark suite by inlining hot reader checks, pre-caching
  builtin type nodes in `SpellingBuilder`, and fast-pathing digit and single-character
  token lookups.
- **Itanium and Rust parsing optimizations.** Substitution lookup in the Itanium
  parser is lazy, avoiding node cloning on unreferenced paths. Rust v0 and legacy
  symbol traversal uses index cursors rather than repeated string slicing, running
  up to 77% faster on deep paths.
- **Bounded CLI stream cache.** CLI `--json-lines` and stream filtering caches enforce
  a 16 MB memory weight bound (`_REMEMBERED_BYTES`), preventing long-running stream
  filters from exhausting memory.

## [0.5.1] - 2026-10-09

### Added

- **`demangle.load_plugins()`** registers the advertised plugins. It is idempotent and
  safe to call from several threads, and a plugin that fails to load is skipped with a
  `RuntimeWarning`, as before.

### Changed

- **Behaviour change: plugins installed through the `demangle.languages` entry-point
  group no longer load on their own.** Call `demangle.load_plugins()` to keep the old
  behaviour; `demangle` the command does so itself. An entry point may carry the name of
  a built-in scheme and replace it, so an environment's installed packages could change
  what `itanium` reads without anyone choosing it; a library that labels symbols for an
  index needs the same answer from every install. Explicit `register_language()` calls
  are unchanged.

## [0.5.0] - 2026-10-07

### Added

- **`tools/upstream_drift.py`.** Scores the library on the references' own test
  vectors as they stand on their `main` branches today -- libcxxabi, LLVM's MSVC
  tests, Swift's `manglings.txt` and rustc-demangle's -- and reports the vectors the
  corpora do not yet hold. A weekly workflow runs it and opens an issue when a new
  vector is misread.
- **PE import thunks.** `__imp__Z3foov`, and `__imp___Z3foov` where i386 COFF adds its
  underscore, read as `import thunk for foo()` in both styles, and `detect` claims
  them. Only a whole mangled name after the prefix counts: `__imp_ReadFile` stays as
  written, and so does the bare `<type>` llvm-cxxfilt's fallback reads there. A legacy
  Rust name behind the prefix is C++'s, hash and all, as llvm-cxxfilt prints it.
- **`language=` takes a sequence of names**, as an allow-list: `language=("itanium",
  "swift")` detects as usual, in the usual order, among those schemes alone, so a
  caller labelling a table it knows holds C++ and Swift has its Objective-C metadata
  and its paths left as they are. Every whole-name entry point takes one --
  `demangle()`, `demangle_strict()`, `parse()`, `signature()`, `demangle_all()`,
  `detect()`, their bytes forms and the text filters. A list is keyed as the tuple it
  names; an empty sequence, or one naming an unknown scheme, is a `ValueError`. A
  sequence always detects, so `("gnuv2",)` is not `"gnuv2"`, which forces the scheme
  on a name its detection declines.
- **`detect(name, strict=True)`**, and `detectb`'s, names the scheme that *reads* the
  name -- the one `demangle()` would use -- or None, rather than the one whose cheap
  claim it matches: `detect("_ZN3Foo")` is `itanium`, and with `strict=True` it is
  None. It costs a parse.
- **`preload(*languages)`** imports schemes now rather than when a name first reaches
  them -- about 7 ms for MSVC -- so a long-running service pays at start-up. Names or
  aliases import those schemes; none imports every built-in. An unknown name is a
  `ValueError`, and nothing is imported.
- **A page on labelling a symbol table**, for a disassembler or a similarity index:
  the allow-list, `detect(strict=True)` as language evidence, `signature()`'s
  `qualified_name` as the label that is the same whichever compiler built the binary,
  `preload()` and the limits.
- **`python -m demangle`** runs the command, for an environment where the `demangle`
  script is not on `PATH`.
- **`demangle -l itanium,swift`**, the allow-list on the command line: a
  comma-separated `--language` detects among those schemes alone, as
  `language=("itanium", "swift")` does. One name still forces its scheme, and a
  trailing comma makes a list of one, `-l gnuv2,`, which detects. An unknown name
  suggests the nearest one and points at `--list-languages`, rather than listing all
  forty names and aliases.
- **`demangle --json-lines`**: one JSON object per name, `mangled`, `demangled` and
  `language` -- the scheme that read the name, or null where it came back unchanged --
  and with `--signature` the fields of `signature()` besides, null for a name nothing
  reads, so every record has the same keys. A name whose bytes are not UTF-8 has one
  more, `mangled_bytes`, those bytes in base64, since `mangled` carries each as a lone
  surrogate that most JSON readers turn into U+FFFD, and `demangled_bytes` where the
  spelling carries them on. `demangled` is what the line would have said, `-p` and
  `--style` applied. Over a stream there is one record per symbol the filter rewrites
  and none for the text around it. `--json` is unchanged: it is the parse tree, and
  scripts read it as such.
- **`demangle -0`**, or `--null`: standard input is whole names each ended by a NUL,
  as `find -print0` and `xargs -0` hand them over, and every answer is ended by a NUL
  rather than a newline -- names given as arguments included. A record is one name,
  never a line to filter, so a name with a space or a newline in it reads whole; a
  multi-line `--tree` is one record. Messages stay lines on standard error.

### Changed

- **Runs on Python 3.11 and 3.12, and on PyPy 3.11.** The floor was 3.13. Nothing in
  the package or its tests needed a newer interpreter, so the change is the declared
  floor, the classifiers, the lint and type targets, and CI rows for 3.11, 3.12 and
  PyPy 3.11. The suite passes unchanged on each.
- **The Swift port follows swiftlang/swift `main` @ `8305a502` (2026-10-07).**
  `@called(once)` is now `@called(exactlyOnce)` (`XO`, and `O` in a lowered function
  type), beside the new `@called(atMostOnce)` (`XOo`, `Oo`). `@convention(com_method)`
  (`V`) is a new lowered-function convention, a coroutine's yields (`Xy`) are read, and
  an index of `INT_MAX` is refused. The reference is rebuilt at that commit and
  `swift-upstream.txt` re-transcribed: 531 / 531, up from 514.
- **`detect()` no longer claims section names and file paths.** MSVC claims a
  `.`-prefixed name only where what follows the dot opens as a type encoding does
  (`.?AV`, `.PEA`, a builtin standing alone), so `.refptr.foo`, `.L123`, `.ARM.exidx`
  and `.CRT$XCU` are no longer `msvc`; Go no longer takes an absolute path
  (`/Users/me/build/foo.o`, `C:\...`) for an import path.
  `demangle()` returns what it did -- the MSVC names never parsed, and Go spelled a
  path as it stood. Every name in the MSVC and Go corpora is detected as before; the
  41 `.objc_category_*` names the MSVC scheme claimed and never read are not claimed
  by it now.
- **`signature()` splits Objective-C runtime data symbols as it splits Swift's
  descriptors.** `_OBJC_CLASS_$_NSData` has `special="Objective-C class"` and
  `qualified_name="NSData"`, where the whole phrase used to be the name; an instance
  variable's class and name are `namespace` and `base_name`, joined by the scheme's
  separator, a space, and a category is named `NSString(Extra)`. The CLI's
  `--base-name` prints the entity alone: `X` for `._OBJC_CLASS_X`.
- **`signature()` splits MSVC's labels from the name they are about**, as it splits
  Itanium's `vtable for`. `??_7Base@@6B@` (`` const Base::`vftable' ``) has
  `special="vftable"` and `qualified_name="Base"`, where `` `vftable' `` used to be the
  base name and `const Base` the namespace; the same holds for the RTTI descriptors,
  the deleting destructors, the closures and iterators, the dynamic initialisers
  (`special="dynamic initializer for"`, the variable for the name) and the thunks
  (`adjustor`, `vtordisp`, `vcall`). What follows a label about its own table is
  dropped: `` C::f`adjustor{16}' `` is `special="adjustor"` and `C::f`, and neither keeps
  the `{16}`, nor a base class descriptor its `at (0, -1, 0, 64)`, nor a vftable its
  `` {for `A'} ``. A label is the symbol's own only at the end of the name and outside
  every template argument, so `` X<&const C::`vftable'>::x `` is the static member `x`.
  The deleting destructors and `vbase dtor` are `is_ctor_or_dtor`, and so is a thunk
  over one: `` Base::`vector deleting dtor'`adjustor{4}' `` is `special="adjustor"` with
  `` Base::`vector deleting dtor' `` for the name. `` `anonymous namespace' `` and the
  function a local static lives in are scopes, where everything before the last `::`
  used to be the namespace. The CLI's `-p` writes the label where MSVC does,
  `` Base::`vftable' `` (it printed `` const Base::`vftable' ``),
  `` Foo `RTTI Type Descriptor' `` (it printed `` class Foo `RTTI Type Descriptor' ``),
  `` char *`RTTI Type Descriptor' ``, `` `dynamic initializer for 'Foo'' ``, and keeps
  what the label says about its table, so a class's vftables stay apart:
  `` B::A::`vftable'{for `D::C'} ``, `` C::f`adjustor{16}' ``. `--base-name` prints
  `Base` (it printed `` `vftable' ``).

- **`signature()` splits a Delphi name's prefixes out of the name**, the same way.
  The calling convention, result and label (`__fastcall`, `bool`, `__linkproc__`,
  `__tpdsc__`) were read as part of the qualified name, which was then not split:
  `@Unit@TForm1@Button1Click$qqrp14System@TObject` is now `Unit::TForm1` and
  `Button1Click` with `calling_convention="__fastcall"`, a template function's result
  is `return_type`, and an `operator` is split before its own spelling. Every label
  the unmangler writes is `special` -- the virtual-definition thunk `__vdthk__` and the
  tables `__frndl__`, `__chtbl__`, `__odtbl__`, `__thrwl__`, `__ectbl__` among them --
  and one with nothing after it is about its scope: `@System@@`
  (`System::__linkproc__`) is named `System`, where its base name was empty. A class
  constructor is named `` `class constructor` ``. A constructor and a destructor
  (`$bctr`, `$bdtr`), a class constructor and a class destructor are now
  `is_ctor_or_dtor`, which the convention in the name had hidden. `operator ()` keeps
  its brackets rather than opening its parameter list with them. The CLI's `-p` writes
  the label where the unmangler does, without the convention:
  `System::__linkproc__ Abort` (it printed `System::__linkproc__ __fastcall Abort`),
  `TStream::__vdthk__`, `__tpdsc__ Forms::TForm`; `--base-name` prints the name alone,
  `Double` for `@$xp$13System@Double`.
- **`demangle --detect --strict`** names the scheme that reads each name, the answer
  `detect(name, strict=True)` gives, under the run's own `--relaxed` and `--max-*`
  bounds. A name none reads is reported on standard error with why, and the status is
  1: `demangle -d --strict notmangled` printed `-` and exited 0, since `--strict` was
  ignored under `--detect`. Without `--strict`, `--detect` answers as before, except
  that a scheme forced by an alias is named by its registered name: `demangle -d -l
  c++` printed `c++`, and now prints `itanium`, as `--detect --strict` and
  `--json-lines` do.
- **`-` as a NAME reads standard input**, in its place among the others: `demangle
  _Z1fv - _Z1gv` reads the pipe between the two. `demangle -` printed `-`.
- **`demangle` with no NAME at a terminal is a usage error**, exit status 2, saying
  how to give it names, rather than a wait for input its user did not know it wanted.
  `demangle -` still reads what is typed. A closed standard input is the same error,
  where it was a `TypeError` traceback.
- **The command answers each line as it arrives.** Output to a pipe was flushed only
  when Python's buffer filled, so `tail -f log | demangle | grep ...` printed nothing
  for the first 8K. It is now flushed once per read of standard input: per line when
  lines trickle in, per 64K when `nm` floods it, which costs nothing measurable. The
  bytes written are the same, `\r\n` and undecodable bytes included.
- **`demangle -h` is the short help, `demangle --help` the whole of it.** Both open
  with the usage and three examples; `-h` then lists the options most runs use,
  and `--help` every option in groups -- reading names, what to print, one part of a
  name, spelling, MSVC suppressions, resource bounds -- followed by the exit statuses
  and where the documentation and the issue tracker are. `--simplified`, a Swift flag,
  had been listed among the MSVC ones. The usage line is one line, so a usage error is
  two rather than eleven, and a flag is no longer broken across lines at a hyphen.
- **A bound the command hit says how to move it**: `_Z1fv: exceeded input length limit
  of 3: '_Z1fv'; --max-input N or --relaxed raises it, for input you trust`.
- **Flags may follow names.** `demangle _Z1fv -b _Z1gv` was an "unrecognized
  arguments" error, because the names after a flag were not collected; flags and names
  now mix in any order, and after `--` nothing is a flag.
- **Ctrl-C ends the command with no traceback**, at any point after start-up, by
  dying of SIGINT, so the shell reports 130 and a `for` loop over `demangle` stops as
  it does for any command Ctrl-C kills; on Windows the status is 130. A pipe closed
  before the last flush (`demangle a b | true`) no longer prints `Exception ignored`
  and exits 120.
### Fixed

- **A called-once function type is read like any other function type**, as the
  reference already did at the previous pin: its parameter labels are read
  (`$s1aySiXOD` was `a@called(once) (Swift.Int) -> ()`), no space separates it from a
  generic signature, and an entity of that type is printed without a colon.
- **An Objective-C tree places a name after the label it follows**, so the selector
  of `.objc_sel_name_b` is no longer found inside `Objective-C`, nor a class called
  `Object` inside `Objective-C class`.
- **A Free Pascal interface wrapper is named by its interface.** The base name
  `signature()` gave a `WRPR_$` symbol ran on past the interface into the entry number
  and the method it forwards to, `#0: SYSTEM.TINTERFACEDOBJECT.QUERYINTERF(...)`; it
  is now the interface alone.

### Performance

- **MSVC demangling is about 12% faster**, with 18% fewer Python calls per name: the
  loops over a qualified name's scopes and a template's arguments test the cursor
  once per step instead of through `eat`, `eof` and four `startswith` calls, and a
  back-reference digit is read where it was already looked at. Byte-identical output
  on every MSVC corpus.

## [0.4.0] - 2026-10-03

### Added

- **`tools/repro.py`.** Given a mangled name, prints this library's reading in each
  style, every installed reference demangler's, a body for the conformance bug form,
  and the corpus line for the fix.
- **Reported corpora, `tests/conformance/reported/<scheme>.txt`**, with no count to
  update: every row must read as recorded. The Itanium regression corpus moved there.
- **A failing conformance pin names what missed**: the first ten names (want, got)
  and the `tools/differential.py` command that lists them all.
- **`hatch run quick`** skips the whole-corpus property checks (marked `sweep`) while
  iterating; CI still runs everything.
- **`CODE_OF_CONDUCT.md`, `CITATION.cff` and `.github/CODEOWNERS`**; CONTRIBUTING
  says how changes get merged, and the bug form asks for the scheme and exact call.

### Changed

- **MSVC nesting follows `Limits.max_depth`**, as Itanium's does, instead of a fixed
  cap of 64: `RELAXED_LIMITS` reads deeper names, a refusal names the caller's own
  bound, and a name nested deeper than the interpreter's stack raises `LimitExceeded`
  from `demangle_strict()`, `parse()` and `demangle_type()` rather than a `ParseError`
  claiming the name is unreadable. `demangle()` still returns the input. Every MSVC
  corpus reads the same under the default limits.
- **Rust v0 nesting follows `Limits.max_depth`** rather than a fixed 256, with the
  same `LimitExceeded("recursion depth")` report past it or past the interpreter's
  stack.

### Removed

- **`ROADMAP.md`.** Its one open item -- the measured shortfall against the upstream
  corpora -- and the schemes deliberately not covered moved to `CONFORMANCE.md`, and the
  worst-case cost of hostile input to `SECURITY.md`. The rest was history, which this
  file and the git log already carry.

### Fixed

- **Auto-detect no longer reads C names as pre-Itanium C++.** A name whose `__` is
  followed directly by type letters, with neither g++ 2.x's `F` nor a class
  (`PyInit__lldb`, `drm_intel_gem_bo_map__wc`), is left alone; `language="gnuv2"`
  still reads it as the reference does. Over 101,625 non-`_Z` symbols from a stock
  Ubuntu library directory, false claims fall from 3 to 0.
- **A malformed Rust v0 name** (`_R` or `__R` and a capital) is no longer read as
  pre-Itanium C++ once the Rust reader refuses it, as `_Z` names already were not.
  CodeWarrior's auto-detect likewise leaves alone a `_Z` or `_R`-and-capital name that
  its own reader refused, so neither pre-Itanium reader claims them.
- **Pre-Itanium C++: evidence from a failed guess at the `__` split** no longer counts
  toward the guess that parses. Eight HP-style names the default style was spelling
  wrongly are now returned unchanged; `language="gnuv2"` with the `hp` style reads them.
- **Rust: a `.llvm.<hash>` suffix that runs into an ELF version**
  (`_RC3foo.llvm.9D1C9369@@16`) is dropped whole, as rustc-demangle does, instead of
  leaving `foo@@16`.
- **Rust: a legacy name with its leading underscore stripped** (`ZN4testE`) is
  detected and read when the whole name parses as a legacy Rust path. rustc-demangle's
  own vectors: 47 / 51 to 49 / 51.
- **A plugin registered in place of a built-in scheme** is no longer undone when that
  scheme's module is imported later, including by a style loading its options during a
  parse, whether it was registered before or after the first call; it also answers to
  the built-in's aliases. A plugin's own aliases win over a built-in's in either order,
  and an alias naming a built-in scheme is refused before the first call as after it.
  Registering the built-in's own `PLUGIN` again puts it back.
- **A `limits` that is not a `Limits`**, `None` included, raises `ValueError` from every
  entry point that takes one. `demangle(name, limits=None)` shared the default limits'
  cache entry, so one such call made later default calls return that name unread. A
  `Limits` subclass that cannot be hashed is refused at the call too, not at the first
  `next()` of `demangle_all()` or `find_symbols()`.
- **A `demangle()` parsing while a language or style was registered** no longer stores
  its answer after the registration emptied the cache, where the stale reading would
  have been served from then on.

### Performance

- **Schemes load on first use.** A built-in scheme, and each style's options for it,
  are imported only when a name reaches them, and installed packages are searched in
  full only when one might declare `demangle.languages`. A first call on `main` imports
  no scheme and takes under a millisecond; one on an MSVC name imports only MSVC's.
- **The result cache keeps two generations of 65,536 names** (was one of 16,384,
  emptied when full), so a second pass over a large library's symbol table hits and a
  name still in use survives turnover. It is bounded in bytes as well as entries, so
  long hostile names cannot grow it past about 100 MB, and the bound holds under free
  threading. A name no scheme is offered is not stored, so a table's plain C names leave
  its room to the mangled ones: a first pass over them is faster, a repeat pass slower
  (about a microsecond each), and each counts as a miss in `cache_stats()`.
- **Faster on the common paths.** Names that are not mangled are rejected about 2x
  faster by `demangle()` and 3x by `detect()`: a scheme with no fixed first character
  declares what a name must contain before it could claim it, and is not asked about
  names without it. Warm `demangle()` calls are about 1.5x faster. Cold Itanium
  demangling of real symbol tables is about 10% faster, with a fifth to a third fewer
  Python calls per name depending on the corpus, and byte-identical output.

## [0.3.0] - 2026-09-29

### Added

- **Ada: real-world corpus and generator from the GNAT runtime.**
  `tools/generate_ada_corpus.py` extracts Ada mangled symbols from `libgnat` and
  `libgnarl`, verifies them against GNU binutils' `c++filt --format=gnat`, and samples
  `tests/conformance/ada-real-world.txt` (1,438 symbols, 100% exact match under
  auto-detection).
- **Broader conformance and documentation checks.** The MSVC type grammar has a dedicated
  enumeration sweep, and documentation examples are checked.

### Changed

- **Faster symbol reading.** Detection uses fewer interpreter frames, Rust v0 back
  references are spelled once per symbol, and D back references avoid a repeated scan
  of identifier spans. The benchmark baseline was updated.
- **Development tools.** Ruff and ty were updated after local lint and type checks;
  tests no longer depend on pytest's internal `pytestmark` layout.
- **The README is a front page again, and the conformance evidence has a page of
  its own.** It had grown to 876 lines, 55% of them the two corpus tables and the
  twenty notes behind them. Those move to `CONFORMANCE.md`, which the site and the
  sdist both carry; the README keeps the quick tour, the examples and a summary.
  `tests/test_readme.py` checks the pinned counts across both files, so which
  page holds a row is editorial rather than something a test decides.
- **The notes behind the conformance numbers are numbered and titled.** They hung
  off the tables on glyphs -- a dagger, a pilcrow, four different asterisks -- with
  no way to jump to one, and two different notes shared a glyph, so an Ada row's
  mark led to the note about ARM64EC markers. Each is a titled subsection now and
  every mark is a link to it.
- **`ROADMAP.md` states what is done with task-list checkboxes** rather than
  strikethrough on a title, which renders as deleted rather than done, with an
  index of the six headings and their counts at the top.
- **Itanium: a non-type template parameter's declarator is spaced as the references
  space it.** In a `<template-param-decl>`, `Tn Pi` was `int*$N` and is `int* $N`, and
  `Tn A3_i` was `int $N [3]` and is `int$N [3]`: a space before the name unless the type
  has a part to put after it, as `llvm-cxxfilt` 18 and `c++filt` 2.42 both print.
- **Itanium, gnu style: a generic lambda's declared template parameters are spelled as
  `c++filt` spells them.** The name goes after the type (`int (*) [3] $N0`), a pack
  puts its ellipsis on the type (`typename... $T0`), a template template parameter is
  `template<typename, int> class $TT0`, and the numbering is one sequence across kinds,
  so `Ty Ty Tn i` is `$T0, $T1, $N2`. The llvm style is unchanged.

### Fixed

- **Itanium: an inheriting constructor is read under both compilers' numberings.**
  clang does not enter the base class type of `CI1`/`CI2` in the substitution table and
  g++ does; only g++'s was read, so a clang name such as `_ZN1DCI21CEN1C4KindES1_` came
  back with `C` where the source says `C::Kind`. A name is read by clang's rule and
  again by g++'s when a back reference runs past the table, and
  `ItaniumOptions.inherited_constructor_substitution` forces either.
- **More precise parsing across Itanium, MSVC, D, Rust, Delphi, and pre-Itanium C++.**
  This includes template substitutions in Itanium, MSVC pointer qualifiers and
  base-class descriptors, D back-reference bounds, Rust v0 integer decoding, and Delphi
  detection of ordinary `@` text.
- **Release checks.** A published release must use a tag matching the package version,
  and the test suite passes type checking with the pinned toolchain.
- **The published documentation site's links to two of its own pages.** The home
  page is a snippet include of the README, so a link written `docs/adding-a-scheme.md`
  resolved from `docs/` and looked for `docs/docs/adding-a-scheme.md`; the worked
  example and the scheme walk-through were unreachable from the pages that introduce
  them, and `mkdocs build --strict` had been failing on it.
- **The node classes a parse tree is made of are documented.** The README teaches
  `from demangle.core.ast import Builtin, Pointer` and matches on them, and the API
  reference rendered three of the module's twenty-three names. All nineteen node
  classes are rendered now, and `tests/test_docs.py` checks that every member a page
  asks for exists -- which found `demangle.schemes.gnuv2._parser.detect`, a name that
  module does not have.
- **D: a back reference that lands inside an identifier's characters is refused.**
  `_D83TypeInfo_S4core8internal5array7casting__T11__ArrayCastTxhTxuZQuFNaNiNeNkMAxhZ5Array6__ZQDlFNaNfkbQDkQDnQByZi`
  has two type back references pointing into the 83-character identifier,
  and both this library and libiberty resolve them; no compiler writes
  one. The span of every length-prefixed identifier is now recorded and a
  back reference target strictly inside a span is refused.
  Found by `tools/mutate.py --seed 30`.

## [0.2.0] - 2026-09-08

### Added

- **`tools/sweep_rust_chars.py`: every Unicode scalar value as a Rust `char`
  const.** `escape_debug` follows CPython's `unicodedata` tables, rustc-demangle
  its own; the gap moves as either side updates. The tool builds the 1,112,064
  names, asks `tools/rustc-demangle-reference`, and buckets the differences.
  Issue #26.
- **Swift: the `async_Main` entry point and its funclets.** An `async` `@main` compiles
  to a symbol called `async_Main`, with no mangling prefix at all, and the funclets
  split off it carry the ordinary suffixes: `async_MainTY1_`, `async_MainTQ0_`,
  `async_MainTu`. swiftlang/swift added them to `manglings.txt` after the pinned
  reference build, which refuses all five rows; `Demangler.cpp` at main stands an
  `AsyncMainEntryPoint` node in for the name and reads what follows as it reads any
  symbol, and this does the same, Mach-O underscore included. Found by putting
  `test/Demangle/Inputs/manglings.txt` at main to the corpus -- the only rows it
  adds. The plugin now screens on `a` as well as `$`, `_` and `@`.
- **A `types` job in `tools/enumerate.py` and `tools/mutate.py`.** Bare `<type>`
  encodings go through `demangle_type`, a different entry point from the one every
  other job exercises, and had no fuzz job of their own: the mutator seeded from the
  two type corpora but read every mutant as a symbol, where a bare type is refused
  before the type grammar is reached. The job reads them as types and asks
  `llvm-cxxfilt --types` and `c++filt -t`, under the Itanium accept rules and one more
  for a vendor extended qualifier over a function type, which the three
  implementations place three ways. Its first 120,000 mutants found one spelling, below.
- **`tools/mutate.py --refusals`: the other direction.** The gate puts to the reference
  only the mutants this library *reads*, so a name it refused and the reference read was
  invisible to it -- and the last three defects found here (MSVC's ellipsis-only
  parameter list, Swift's six uncounted context kinds, and the two D shapes below) were
  all of that kind, found by asking the question by hand. The mode asks it for every
  scheme with a reference: what the reference says about each refused mutant, printed
  as a list to triage rather than a count to pin, because most of what comes back is the
  reference reading past its grammar and the rest is a defect. It runs each batch under
  a memory cap and a timeout, because binutils' D demangler takes gigabytes on a mutant
  whose back references chain, which this library refuses in milliseconds at its
  substitution limit. Everything it reports over the pinned draw and does not find is
  now pinned in the schemes' tests as a refusal with the reference's reason: libiberty's
  three D leniencies, its empty return-type marker after a pre-Itanium template
  function, and the Swift reference reading `$sS` as `Swift.String` because
  `pushBack` steps back over a `nextChar` that did not advance at the end of the name.
  `llvm-undname`'s 124 are its known leniencies -- trailing input ignored, unknown
  letters in calling-convention and qualifier positions, `?` inside identifiers,
  `<>`, structors with return types -- and `c++filt --format=gnat`'s bracketed
  answers are read as the refusals they are.
- **A reference for pre-Itanium C++, built from source.** Nothing current reads one of
  these names: binutils 2.42's `c++filt` offers no `--format=gnu`, `lucid`, `arm` or
  `hp`, and GCC 9 removed the demangler from libiberty, so every claim about the scheme
  rested on a corpus recorded once. `tools/cplus-dem-reference/build.sh` fetches GCC
  8.3.0's `cplus-dem.c` and the five helpers it calls -- the tree the corpus was
  transcribed from, pinned by tag and by checksum -- and compiles them behind the
  line-per-name front end the other references use. It reproduces the corpus 1,324 of
  1,324 in all four styles and both `DMGL_PARAMS` settings, and GCC 8.5.0's copy answers
  identically over 100,000 mutants. `tools/enumerate.py` and `tools/mutate.py` gained a
  `gnuv2` job, run in CI, and what they found is recorded in the tool's README: over
  420,000 mutants this library never reads a name libiberty refuses, and every divergence
  is libiberty spelling a gap round something it should have refused, taking what follows
  a finished argument list for the start of another, or stepping over the character after
  a template's arguments without checking it is the `_` -- each recognised by
  `ACCEPTED["gnuv2"]` and each checked against every recorded spelling in the corpus,
  which none of them matches, so that what the tools report is what is left.

### Changed

- **The checks that were not checking.** The cross-scheme import rule knew three scheme
  names and walked past the other eleven; it discovers every directory under `schemes/`
  and refuses to pass over none. The `core.spelling` rule matched only a dotted module
  path, so `from demangle.core import spelling` walked through it; a `from` import now
  records the name behind the `import` as well, with a self-test that the rule fires on
  that form. `core/style.py` was excused from the layering test wholesale; only its lazy,
  in-function scheme imports are excused now. `bench.py --check` exited 0 with no
  baseline and ignored a phase the baseline did not name; both are failures. Its
  `everything` corpus was seven files under a comment claiming every corpus, and is
  `sampled` with the comment made true. The sdist carries `mkdocs.yml`, so a
  documentation build from the tarball has its configuration. `tools/differential.py`
  reads a gzipped corpus, replays `d-libiberty.txt` again now that it is at 366 of 366,
  and scores a name both sides refuse as agreement. The parity test offers every style
  a name each scheme actually reads, where `_Z1fv` had exercised Itanium alone, and the
  best-effort conformance test runs over every corpus file rather than a list that went
  stale as files were added. Issue #9.

### Fixed

- **Itanium: a module name directly on a constructor or destructor is refused.**
  `<unqualified-name>` puts `[<module-name>]` on an operator name, a source name or an
  unnamed type, and not on `<ctor-dtor-name>`: a structor's module is the one on the
  class's own name, `_ZNW4llvm6ModuleC1Ev`. `_ZNStW9rGPRClassC2Ev` therefore names
  nothing, and `llvm-cxxfilt`'s `parseUnqualifiedName` refuses a `C` or `D` after a
  module on exactly that ground. This read it as `std::std()`, the module dropped,
  and an accept rule had been added to `tools/enumerate.py` on the strength of
  `c++filt` reading it too -- which it does, as `std::rGPRClass@rGPRClass()`, making
  the module the class. Neither is a declaration the encoding spells; the rule is gone
  and the name is refused. In the same pass, the rule for the `I <template-arg>* E`
  argument pack, which had been widened to ignore `c++filt`'s reading altogether, is
  back to accepting only where `c++filt` refuses the name or where the pack is nested
  inside a `J` pack, the one shape on which its reading has no more authority than
  ours: `c++filt` is the only reference that reads that pack form, and its reading of
  a well-formed one is a second opinion, not noise.
- **Itanium: a constructor used as a type does not repeat the outer class.**
  `_ZN4LinkD0ENSbIwSt11char_traitsIwESaIwEEC2Ev` is a destructor of
  `Link` whose first parameter is a constructor of
  `std::basic_string<wchar_t, ...>`. This printed `::` (llvm) or
  `::Link` (gnu). The outer destructor marks the prefix as having no
  base name; that flag leaked into the inner nested name, so the
  constructor of the substitution-plus-arguments treated
  `basic_string` as nameless. llvm-cxxfilt and c++filt both print
  `::basic_string`. `_ZN1AD0EN1BC1Ev` still agrees.
  `tools/mutate.py --seed 28`.
- **MSVC: an extern-C marker is not followed by a variable.**
  `?overloaded_fn@@$$J04HA` is `$$J0` -- a function mangled although
  it is extern "C" -- then `4HA`, a data-storage encoding. This
  printed `int overloaded_fn`. llvm-undname refuses. `$$J0` marks a
  function; `?overloaded_fn@@$$J0YAXXZ` still reads, and
  `?overloaded_fn@@3HA` is still the variable. `tools/mutate.py
  --seed 23`.
- **tools: llvm-undname repeating const after const volatile.**
  `?foo_aay144cbh@@YAXAAY144$$CBSAHH@Z` is `$$CB` over `S` -- const
  over `int *const volatile`. This spells `int *const volatile`;
  llvm-undname prints `int *const volatile const`. The tool already
  accepted `int *const const` for `$$CBQAH`; the extra word after the
  pair is the same gap. `tools/mutate.py --seed 23`.
- **Itanium: a requires-clause follows a function-type return.**
  `_ZN5test21AIiEEF1fEzQ4TrueIT_E` is a function named `test2::A<int>`
  returning `f ()` and taking `...`, with `requires True<T>`. The
  clause is a suffix of the declaration, after the whole declarator:
  `f test2::A<int>(...)() requires True<T>`. It was concatenated
  before the return type's `()`, so this printed
  `requires True<T>()`. llvm-cxxfilt puts the `()` first; c++filt
  refuses. `_Z1fIiEvzQ4TrueIT_E` still agrees.
  `tools/mutate.py --seed 21`.
- **tools: llvm-undname's reading of a `$$h` identifier is kept.**
  `?b@FTypeWithQuals@@3U?@YAHXZ@$$h4U<unnamed-type-v>@?1??1@YAHXZ@A`
  is `$$h` in the middle of a local type's name, not a hybrid marker.
  llvm-undname reads it as identifier characters too, and glues `?` to
  `FTypeWithQuals`; this keeps the space. The tool stripped the marker
  and asked again; that name is unreadable, and the refusal overwrote
  the original answer. A substitute the reference also refuses is not
  a second opinion. `tools/mutate.py --seed 20`.
- **tools: llvm-cxxfilt refusing a constructor whose name is a module.**
  `_ZNStW9rGPRClassC2Ev` is `std::std()` here: `St` is the prefix,
  `W9rGPRClass` a module on the constructor, `C2` the marker. A
  constructor repeats the prefix, and `_ZNStC2Ev` is `std::std()` to
  llvm-cxxfilt too. With the module, llvm-cxxfilt refuses; c++filt
  prints `std::rGPRClass@rGPRClass()`, using the module as the class.
  `_ZNW4llvm6ModuleC1Ev` -- the module on the class -- still agrees
  with both. `tools/mutate.py --seed 20`.
- **tools: llvm-cxxfilt stacking a reference on a pack return.**
  `_Z1fIJicdEEPFvDpT_EPFRDpRPS0_ES8_S1_DpS4_S6_` is a mutant of
  libcxxabi's pack-expansion vector with `R` where the inner `v` was:
  a function whose return is `R Dp RPS0_`. This prints
  `int*&, char*&, double*& (*)()`; llvm-cxxfilt prints `double*&&`
  on the last member, stacking a second `&` instead of collapsing.
  c++filt refuses. `R` over `T&` is `T&`, and a declarator over a
  pack applies to every member. No compiler writes a function that
  returns a pack. The corpus neighbour still agrees.
  `tools/mutate.py --seed 19`.
- **tools: a nested I-pack expansion llvm-cxxfilt refuses.**
  `_ZN1Scv7MuncherIJDpPT_EEIJIivEA_iEEEv` is
  `S::operator Muncher<int*, void*, int (*) []><int, void, int []>()`
  here. llvm-cxxfilt refuses the nested `I` pack; c++filt prints
  `Muncher<int, void*, int (*) []>` -- the `P` of `DpPT_` landed only
  on the last member of `IivE`. A declarator over a pack applies to
  every member, which is also what c++filt does for the non-nested
  `IIivE` form g++ actually wrote. The tool already accepted llvm's
  refusal of `II`; `JI` is the same pack inside a `J`.
  `tools/mutate.py --seed 18`.
- **D: a `*` in a length-prefixed identifier is refused.** `6En961*` is
  six characters including a star, which is not a D name. The type still
  parsed, so `_D3std6stream9BOMEndianyG5E3std6system6En961*` came back
  `std.stream.BOMEndian`. libiberty refuses. `_D1aE3foo6En961i` still
  reads. `tools/mutate.py --seed 17`.
- **tools: llvm-cxxfilt writing a raw high byte before a hex digit.**
  `_Z1fIXtl5HellotlA6_cLc155ELc101ELc108ELc108ELc111EEEEEvv` is
  `Hello{"\x9B""ello"}` here: `155` is the byte `0x9B`, and `e` would
  otherwise be a third hex digit. llvm-cxxfilt 21 emits the raw byte
  with no split. The tool already accepted a raw high byte; a following
  hex digit is the same gap. `tools/mutate.py --seed 17`.
- **MSVC: a qualifier in front of a back-referenced deduced return is kept.**
  `?C?4@` is volatile over a back reference to `<auto>`, the same gap
  `?B?<auto>@@` already named: llvm-undname's `CustomTypeNode` does not
  print a custom type's qualifiers, so
  `??R<lambda_1>@...?C?4@H@Z` comes back `<auto>` there and
  `<auto> volatile` here. The tool accepts the dropped word.
  `tools/mutate.py --seed 15`.
- **D: a length-prefixed symbol argument with leftover in the bound is refused.**
  `_D8demangle23__T4testS119symbol3fooZv` is `S11` then `9symbol3foo`:
  nine characters of name and an `o`. The length looked exact because the
  leftover was read as `ifloat`, and this printed `demangle.test!(symbol3fo)`.
  libiberty refuses. `S116symbol3foo` -- eleven characters of `symbol.foo` --
  still reads. `tools/mutate.py --seed 15`.
- **Itanium: a constructor does not repeat the friend marker.**
  `_ZN1AF3fooC1Ev` is `A::friend foo::foo()` to llvm-cxxfilt and
  `A::foo[friend]::foo()` to c++filt; this printed `friend` on the
  constructor as well. Friend marks the declaration, not the class name
  being repeated. `_ZNSt8ios_base7failureF5cxx11C2EPKcRKSt10error_code`
  is the same shape, a mutant of the `[abi:cxx11]` constructor with `F`
  where `B` was. `tools/mutate.py --seed 15`.
- **Itanium: llvm-cxxfilt dropping a function type from a cast is a gap.**
  `_ZN5test21hIPFfvEEEvT_DTccPFDTclfL0p_EEvELi0EE` is
  `void test2::h<float (*)()>(float (*)(), decltype(const_cast<decltype(fp()) (*)()>(0)))`
  here. llvm-cxxfilt prints `const_cast<decltype(fp()) (*>(0)` -- the
  parameter list and the grouping parenthesis gone, which is not a
  declaration -- and c++filt refuses. `_Z1fDTccPFvvELi0EE` is the same cut
  on `const_cast<void (*)()>(0)`. The tool accepts the unbalanced spelling.
  `tools/mutate.py --seed 14`.
- **Objective-C: `.cxx_destruct` and `.cxx_construct` are selectors.** Clang
  synthesises `-[Foo .cxx_destruct]` and `-[Foo .cxx_construct]` for a class
  that has C++ instance variables. The selector opens on a `.`, so it failed
  the identifier test and the name came back unread -- Apple spelling, GNU
  `_i_Foo__.cxx_destruct`, and the length-prefixed block invoke. Nothing else
  clang writes opens a selector that way.
- **Itanium: a template parameter in a special name is refused.**
  `_ZTVN4llvm17ConstantUniqueMapIcNS_4TypeENT_10UndefValueELb0EEE` is a vtable
  whose third argument is `T_::UndefValue` with `T_` bound to `char` by that
  specialisation's own list, and printed as
  `vtable for llvm::ConstantUniqueMap<char, llvm::Type, char::UndefValue, false>`.
  llvm-cxxfilt and c++filt both hand the name back. A compiler writes the
  argument as the type it is -- `_ZTVN1AIccEE` is `vtable for A<char, char>` --
  because a vtable is emitted for a complete specialisation. The same type as a
  name, `_ZN1AIcT_EE`, is still read: llvm-cxxfilt prints `A<char, char>`.
  `tools/mutate.py --seed 12`.
- **D: a symbol template argument that opens on a template instance is in
  the grammar.** `S__T...` is `S Number_opt QualifiedName` with no number, and
  the qualified name is a template instance. libiberty's `dlang_identifier`
  wants a number and refuses the name; this reads it. `_D1w__T1bS__T1cZZ1xi`
  was already pinned. `tools/mutate.py --seed 9` reached the same shape
  inside a 44-character instance:
  `_D13testexpansion44__T1sTS13testexpansionS__T1sTiZ...` is
  `testexpansion.s!(testexpansion, s!(int).s(int).Result)...` here and
  unreadable to `c++filt --format=dlang`. The tool accepts the refusal.
- **Itanium: a pack named outside any expansion, when both references print
  the first member.** `_Z2f3IJifEE3DpPKT_` is `T_` bound to `JifE` with no
  `Dp`: this prints `(int const, float const)`, llvm-cxxfilt and c++filt both
  print `(int const)`. The tool already accepted the shape where they
  disagree with each other or where c++filt refuses; they can also agree on
  the first member. No compiler writes it. `tools/mutate.py --seed 10`.
- **Itanium: a pixel vector of dimension 0 is refused.** `_Z1hDv0_p` is
  AltiVec `__vector pixel` of length 0. llvm-cxxfilt refuses a vector
  dimension that does not open on 1-9 and c++filt refuses `p` altogether,
  so both hand the name back; this printed `h(pixel vector[0])`. A
  compiler does not write one. `Dv0_i` is still read -- c++filt prints
  `__vector(0)` -- because a style must not decide whether a name parses.
  `tools/mutate.py --seed 10`.
- **Pre-Itanium C++: libiberty's empty first argument is a gap, not a
  declaration.** `__dl__17T5__pt____3fooiRT0iT2iT2` comes back
  `T5__pt____3fooiRT::operator delete(, int, int, int, int)` from the
  reference: an argument list that opens with a comma. This reads the
  identifier, `foo::__dl__17T5__pt__(int, foo &, ...)`. The tool's gap
  rule already recognised `( const)` and `()`; `(,` is the same empty
  slot with no space. `tools/mutate.py --seed 9`.
- **Itanium: a non-UTF-8 byte in a string literal stays escaped, against
  llvm-cxxfilt 21 writing the raw byte.** `Lc208E` is the byte `0xD0`, which is
  not UTF-8 on its own. This prints `\xD0`, the byte the name says; llvm-cxxfilt
  21 emits the raw byte into the demangled string, which is not a declaration
  and which a UTF-8 reader cannot even load. The tool accepts that where
  replacing each high `\xHH` with the byte reproduces llvm-cxxfilt's answer.
  `tools/mutate.py --seed 9`.
- **Itanium: an octal string escape before a hex digit is split the way a hex
  escape is.** `"\xF""ello"` was already closed and reopened so `\xF` followed
  by `e` does not read as `\xFe`. The same split applies after `\0`..`\6`:
  llvm-cxxfilt prints `"\2""e"`, and `\27` is one character. A mutant of the
  `Hello{"Hello"}` vector,
  `_Z1fIXtl5HellotlA6_cLc2ELc101ELc14ELc108ELc111EEEEEvv`, came back
  `Hello{"\2e\xElo"}` where llvm-cxxfilt writes `Hello{"\2""e\xElo"}`.
  `tools/mutate.py --seed 8`.
- **Itanium: a cv- or ref-qualified function type returning an array, as a
  parameter.** The types job already accepted `KFA_iE` / `FA_iRE` as bare encodings,
  where llvm-cxxfilt writes the qualifier after the array's brackets and this before
  them, and `c++filt` refuses -- C++ has no function returning an array, and each
  printer is applying the order it gives every function type. Length six under
  `_Z1f` reaches the same shape as a parameter: `_Z1fKFA_iE` is `f(int () const [])`
  here and `f(int () [] const)` there; `_Z1fFA_iRE` is `f(int () & [])` against
  `f(int () [] &)`. The tool accepts that placement on a symbol the way it already
  did on a type. Found by `tools/enumerate.py --length 6`, twelve unexplained names.
- **Itanium: an imaginary qualifier over a substitution or a member pointer keeps the
  declarator.** `_Z1fFiEGS_` is `G` over `S_`, and `S_` is the function type `FiE`:
  llvm-cxxfilt prints `f(int (), int  imaginary)`, the `()` dropped the way it drops
  them from `_Z1fGFaE`; `_Z1fA_iGS_` loses the `[]` the same way; `_Z1fGMiFiE` --
  imaginary over a member pointer to a function -- comes back `f(int (int::*
  imaginary)` with a parenthesis it does not close. `c++filt` refuses all three.
  This keeps the declarator, as it already did for the written-out `GFaE` / `GPFvE`
  shapes. Found by `tools/enumerate.py --length 6` under `_Z1f`, twenty-four of the
  unexplained names.
- **JNI: a character outside the Basic Multilingual Plane is two escapes, not two
  characters.** `_0XXXX` is one UTF-16 code unit, and javac writes `_0d83d_0de00` for a
  method called `😀`. Taken one escape at a time the pair came out as two lone
  surrogates, a string Python will not encode, so a caller writing the result to a
  file, a socket or JSON got a `UnicodeEncodeError` out of `demangle()`, which is
  documented never to raise. The pair is one character now, and a surrogate on its own
  -- which no Java identifier holds -- refuses the name. Found by hand, probing the
  scheme's escapes; `tests/test_jni.py`'s encoder now writes UTF-16 units the way javac
  does, so the round trip covers it.
- **Itanium: a generic lambda's `auto` is a parameter of the lambda's own level, and
  nothing else's.** ABI 5.1.8 mangles a use of `auto` in a generic lambda's parameter
  list as the artificial template parameter of the lambda's own list. A reference that
  found nothing bound was spelled `auto` whatever level it named, so
  `_Z1fIEvDTLUlT_E_EE` -- `T_`, level 0, `f`'s empty argument list, inside a lambda
  that stands at level 1 -- read `f<>(decltype([](auto){...}))`, and
  `_Z1fIiEvDTLUlT0_E_EE`, which asks `f<int>` for a second argument, read the same.
  `llvm-cxxfilt` refuses both and spells `auto` only for a miss at the lambda's level,
  `TL0__` under `f<int>` or `T_` where nothing encloses the lambda; this now does the
  same. What the compilers write is unchanged: g++ and clang mangle the closure passed
  to `h6(T, T)` as `_Z2h6IZ4use3vEUlT_E_EvS0_S0_`, `S0_` being the entry the lambda's
  `T_` made, resolved against `h6`'s arguments where it is read. `tools/mutate.py
  --seed 4`, one of three names, the other two carrying the `I <template-arg>* E`
  argument pack g++ wrote before `J`, which `llvm-cxxfilt` refuses and `c++filt` reads
  and which the tool now accepts where `c++filt` refuses the name for a reason of its
  own.
- **MSVC: a conversion operator's vtordisp thunk left the name unfilled.** A
  conversion operator's name is the type it converts to, which is the return slot, and
  the vtordisp form built its spelling before that slot was read:
  `??BEDerived@@$4PPPPPPPM@A@EAAPEAXI@Z` came back
  `EDerived::\0conversion\0`vtordisp{-4, 0}'`, the placeholder and its NULs in the
  output where `llvm-undname` writes `EDerived::operator void *`vtordisp{-4, 0}'`.
  The same form with no return type is refused, as the plain conversion operator is.
  `tools/mutate.py --seed 4`. The same draw put `PB?<decltype-auto>@@` -- a pointer
  to a const custom type, which no compiler writes -- to `llvm-undname`, whose printer
  writes none of a custom type's qualifiers; `tools/enumerate.py` accepts that where
  the qualifier stands after the brackets and the names agree otherwise.
- **Rust: the `Other_Grapheme_Extend` characters are escaped in a `char` const.**
  `char::escape_debug` escapes a grapheme-extending character so it cannot attach
  itself to the opening quote, and `Grapheme_Extend` is `Mn | Me |
  Other_Grapheme_Extend`; the categories stood in for the first two and the third,
  which is an explicit list in Unicode's `PropList.txt`, was left out as not worth a
  table. `_RINvCsdEttCVZFADF_8features10const_charKcddf_EB2_` printed U+0DDF, a
  Sinhala vowel sign, bare where rustc-demangle writes `'\u{ddf}'`. The list is
  carried now -- fifty-six code points, found not by copying the property file but by
  putting all 1,112,064 scalar values to the reference as a `char` const and keeping
  every one it escapes and the categories do not. What that sweep leaves is the
  Unicode version gap: 9,906 code points assigned in 16.0 that CPython's 15.1 tables
  hold unassigned, escaped here and printed there, and U+1171E, which 16.0 moved from
  `Mn` to `Mc`. `tools/mutate.py --seed 4`.
- **D: a type back reference is read only from before the one being resolved.**
  `dlang_type_backref` bounds each type back reference by the position of the one it
  is resolving, so a chain of them walks the name backwards and ends. Without the
  bound, `_D3std4conv__T7enumRepTyAaTEQBa6socket12SocketOptionVQBaiX0ZQBuyQBo` -- a
  scope's function type whose parameter is `QBa`, pointing at the enum the scope is
  part of, whose spelling reaches the same `QBa` -- was read from inside itself two
  hundred levels deep, each level's speculative scope type giving way to a plain name
  only where the depth ran out: two kilobytes of `SocketOption(SocketOption(...` for a
  mutant `c++filt` spells `std.socket.SocketOption(std.socket.SocketOption, int...)`
  in one level, which this now spells too. The bound is part of the memo's key, since
  what a target reads as depends on it. `tools/mutate.py --seed 5`.
- **Go: a linker-generated symbol is the linker's text, and a `%` inside a struct tag
  is not an escape.** What follows `go:` or `type:` was read as a package-qualified
  declaration -- the first `.` after the last `/` being the package separator -- and
  three things went wrong with that. `type:.eq.[2]string`, no slash and a leading
  dot, lost the dot: `type:eq.[2]string`, thirteen corpus rows pinning the loss. With
  a slash, the "package" was whatever stood before the last one, and the tree
  reported `go:itab.*os.File,io.Reader` as being in package `itab` and
  `example.com/x.F[go.shape.[]internal/sync.node]` as being in
  `example.com/x.F[go.shape.[]internal/sync`, since an instantiation's and a
  receiver's type strings carry paths of their own. And a type string quotes a struct
  tag verbatim, so `type:.eq.struct { S string "json:\"50%\""; K example.com/tag/v2%2e5.K }`
  -- go1.24.7 output for a map keyed by a tagged struct -- was refused outright at the
  tag's `%\"`, a real symbol declined for a malformed escape it does not have. Now a
  generated symbol is not split at all and has no package, receiver or instantiation;
  the package of a declaration ends before the first `(`, `[` or `"`, none of which
  an import path may contain; and escapes decode everywhere outside double quotes
  and nowhere inside them, so `main..dict.Gen[example.com/tag/v2%2e5.K]` reads
  `main..dict.Gen[example.com/tag/v2.5.K]` where the bracketed path was left
  encoded before. `tools/generate_go_corpus.py` took the last whitespace-separated
  field of an `nm` line as the name, which kept `}` of every instantiation over a
  struct shape; it takes the whole name now, and the corpus module gained a tagged
  struct and a generic type over it, so the corpus carries these shapes.
- **Itanium: a modifier over an empty parameter pack dropped the argument.**
  `_Z1fIJEPT_E` writes `P` over `T_`, and `T_` is the empty pack `J E`: there is
  nothing to point to, and `c++filt` refuses the name. `llvm-cxxfilt` prints `f<*>`,
  the modifier alone, and this printed `f<>` -- the argument dropped the way an empty
  pack is dropped, which reads as a name with one argument fewer than it has. The same
  for a reference, a qualifier, an array, a member pointer and a complex; an expansion
  over an empty pack, `DpT_`, spells nothing on purpose and is untouched. Refused now.
  Found by `tools/enumerate.py --length 6`, the four unexplained names under `_Z1fI`.
  The same run's twelve under `types` are one shape, a cv- or ref-qualified function
  type returning an array -- `KFA_iE`, which C++ has not, and `c++filt` refuses --
  where `llvm-cxxfilt` writes the qualifier after the array's brackets and this
  before them; the tool now accepts that placement, as it does the vendor-qualifier
  one.
- **Itanium: an abbreviation's structor behind an internal-linkage marker.** `_ZNSiLD1Ev`
  is `std::basic_istream<char, std::char_traits<char>>::~basic_istream()` to
  `llvm-cxxfilt`, the scope spelled in full as it is for `_ZNSiD1Ev`; this looked past
  the abbreviation, saw the `L`, and spelled `std::istream::~istream()`. Nothing
  writes the marker there and `c++filt` refuses it. `tools/enumerate.py --length 6`,
  the one unexplained name under `_ZN`.
- **Pre-Itanium C++: a `_Z` or `__Z` name is never claimed.** The Itanium reader is
  offered every such name first, and one it refuses was offered on down the list,
  where a Mach-O `__Z` name -- full of the `__` this grammar takes for a separator --
  could read as a method named `__ZNKSt3` of a class named after the rest of it. No
  g++ 2.x name opens with `_Z`. Seen once, on a name the Itanium reader refused under
  a forced numbering rule; none of the 600,000 real names it refuses in the symbol
  lists on this box was claimed, and now none can be.
- **MSVC: a free or static function's `noexcept` was read and then dropped.** `_E`
  stands in place of the `Z` that ends a signature, and `?f@@YAXX_E` is
  `void __cdecl f(void) noexcept` to the reference; this kept the specification with
  the member qualifiers, which a free or a static function does not print, so it came
  back `void __cdecl f(void)`. No compiler writes `_E` on a function's own symbol --
  clang writes it only inside a function type -- so this is the reference's reading of
  a name none writes, spelled as it spells it. Found by `tools/enumerate.py --length 6`,
  which reads 12,204,240 strings under `?f@@` and disagreed with `llvm-undname` on 120
  of the 1,031 it read; the length-4 run the gate makes never reaches the marker.
- **Itanium: a data member or closure prefix over a back-reference or `St` is
  refused.** The prefix before the `M` is a member source name or a specialisation,
  spelled where the closure is; `llvm-cxxfilt` reads a back-reference or `St` there
  and goes round again without looking for the `M`, so it refuses `_ZNStM1xE`, which
  `c++filt` reads as `std::x` and this did too -- and a mutant of libstdc++'s
  `codecvt` destructor, `_ZNStMcodecvtI...ED2Ev`, read here as
  `std::operator~::operator*::operator unsigned short<...>::~()` where both references
  refuse. `tools/mutate.py --seed 2 --count 200000`. The third draw, `--seed 3`,
  found two reference disagreements over encodings no compiler writes, both now
  accepted in the tool: a pack with members standing as a type outside any expansion,
  which this reads as one type per member, `llvm-cxxfilt` as the first member and
  `c++filt` not at all; and a cv-qualified function type returning a function type,
  where `llvm-cxxfilt` writes the qualifier after the inner `()` and this before it.
- **`tools/mutate.py --seed 1 --count 200000`**, a second draw of the same size,
  found one more reference leniency and no defect: libiberty takes g++ 2.x's `__op`
  conversion-operator marker before it looks for the type, so a function merely called
  `__op` -- `__op__Fi` -- is `operator (int)` to it, an operator converting to nothing,
  where this reads the identifier. Accepted in the tool and pinned in the tests.
- **Four finds from `tools/mutate.py --count 200000`**, four times the draw the gate
  runs, one per reader:
  - Itanium: a constructor or destructor of a class declared in a module repeated the
    module -- `_ZNW4llvm6ModuleC1Ev` was `Module@llvm::Module@llvm()` where both
    references say `Module@llvm::Module()`, since `CtorDtorName` prints the scope's
    base name and a `ModuleEntity`'s base name is the name inside it.
  - Itanium: a new-expression took any expression as its initialiser, answering
    `new int((int)())` for `nw_icvi_E`; `pi`, the braced form, or the closing `E` are
    all libiberty and LLVM take, and all this takes now.
  - MSVC: an adjustor's displacement is printed as a 32-bit unsigned value by the
    reference, so `W?B@` is `adjustor{4294967295}` and negative zero `adjustor{0}`,
    where this wrote `-1` and `-0`. No compiler writes either; LLVM's main branch spells
    both as 18 does.
  - D: a symbol argument written `_DQ...` counts as a name only where the back reference
    points at one, which `dlang_symbol_name_p` checks and this did not, so `S_DQiZv`
    -- a reference into the middle of a type -- came back `abc!()` where the reference
    refuses.
- **Itanium: a lambda in a variable's or a member's initializer, as GCC 12 and Apple's
  clang number it.** The prefix before a closure's `M` -- the `ns::g3` of
  `ns::g3::'lambda'(...)` -- is a substitution candidate under the ABI, upstream clang
  and GCC 13 (`-fabi-version=18`); GCC 12 (`-fabi-version=17`) and every version before
  it wrote the `M` and skipped the entry, and so does Apple's clang in every version,
  so every back-reference after the lambda's opening in such a name is one lower than
  the ABI says. GCC 13 still emits the old spelling as an alias beside the new. Read
  by the ABI's rule, as this and every reference read it, such a name resolves each
  reference one entry early: `_ZNK2ns2g3MUlNS_3BoxIiEES1_E_clES1_S1_` came back
  `ns::g3::'lambda'(ns::Box<int>, ns::Box)::operator()(ns::Box, ns::Box) const` from
  llvm-cxxfilt 18, LLVM's main branch, c++filt 2.42 and this -- `ns::Box` bare, a
  template with no arguments, as a parameter type -- and a generic one came back
  `operator()<int>(ns::g1, ns::Box, ns::Box)`, the variable's name as a type. In
  Homebrew's macOS bottles of Apache Arrow, DuckDB and RocksDB, 663 names read only
  with the prefix left out and none only with it in; read by the ABI's rule, every one
  of them put `std::function`'s allocator over the member the lambda initialised
  rather than over the closure, and RocksDB's `[](const Endpoint&, const Endpoint&)`
  lost the reference on its second parameter. This reads a `__Z` name by Apple's rule
  and a `_Z` name by the ABI's, as it already does for Apple's `auto` rule, and where a
  back-reference then runs past the table or names something no type can be -- the
  closure prefix itself, or a template with no arguments after it -- reads the name
  again under the other rule, or under the other pair, since upstream clang targeting
  Darwin is the opposite of Apple's fork on both. `ItaniumOptions
  .closure_prefix_substitution` forces either rule. Found by compiling the stress file
  with g++ 13, which wrote both spellings of every such lambda, and by the retry
  itself, which turned up the 663; established against `-fabi-version=17` and `18`,
  against clang 18 targeting Linux and Darwin, against the bottles' symbols and the
  declarations behind them, and against libcxxabi's own vector
  `_ZNK1xMUlTyT_E_clIiEEDaS_`, whose expected `operator()<int>(x)` is the same defect.
  The reference-defects corpus carries six of GCC 12's spellings and two of Apple's
  with their declarations.
- **Itanium: a back-reference to a template with no arguments after it, or to a
  closure prefix, standing as a type, is refused.** The signal above, applied where
  there is no other rule to try: `_Z1fN2ns3BoxIiEES0_` was `f(ns::Box<int>, ns::Box)`
  here and in both references, and is not a name. The same signal now serves Apple's
  `auto` rule as well as the closure-prefix one, since a reference one entry short lands
  in range far more often than past the end. A bare template is legal in one place, as
  the argument for a template template parameter, and the check knows it -- which is
  also its limit, and the limit found a wrong row in this project's own hand-checked
  corpus: libceres's `__func<..., allocator<SK_>, ...>` from Homebrew's Apple-clang
  bottle, transcribed without its Mach-O underscore, had been read under the common
  rule, where `SK_` is `std::__1::allocator` itself, and recorded as
  `allocator<std::__1::allocator>`, a shape nothing in the grammar calls wrong. It is
  the closure, as libc++ declares it; the row now carries the underscore that says so.
- **Itanium: a `long double` template argument from g++ on x86 was read as the wrong
  number.** g++ writes the x87 value at the width of the type, sixteen bytes on x86-64
  and twelve on i386, so `1.5L` is `Le0000000000003fffc000000000000000E`: six bytes of
  zero padding first, because the encoding is most significant byte first. Thirty-two
  digits is also an IEEE quad's width, and that is what this read them as, printing
  `0x0.000000003fffcp-16382L` -- a wrong number, not a refusal. `llvm-cxxfilt` on
  x86-64 refuses the name for not being the twenty digits it expects (so the reference
  never saw the defect, and cannot read its own platform's compiler output here);
  `c++filt` brackets the digits without reading them. The twelve zero digits that
  lead every padded x87 value tell it from a quad, at the price of a quad denormal
  below 2^-16414, which now reads as the x87 value it also spells. The i386 form,
  twenty-four digits with four zeros in front, reads too. Found by compiling a stress
  file of modern C++ with g++ 13 and clang 18 and putting every symbol to both
  references; every expected value is what `printf("%La")` printed for the same
  literal in the same build.
- **Itanium: a string-literal template argument that is not UTF-8 came back as
  Latin-1.** `tlA3_cLc104ELc200EE` spelled `"hÈ"`: the byte `0xC8` is not `È`, and the
  docstring said each such byte would be escaped. It is now -- `"h\xC8"`, with the
  `""` break before a following hex digit that the reference writes -- while a
  sequence that is UTF-8 still decodes, so `"hé"` reads as itself whether g++ wrote its
  bytes unsigned or clang wrote them signed.
- **Itanium: a bare substitution was read as a name.** `_ZZ1fPiES_` came back
  `f(int*)::int*` -- a local entity that is a type -- and `_ZZaSFvOEES_`, a fuzzer's
  find recorded in libiberty's own test suite, came back
  `operator=(void () &&)::void () &&`. A back-reference stands where a name goes only
  as an `<unscoped-template-name>`, and that production ends in `<template-args>`.
  `llvm-cxxfilt` refuses the bare form; libiberty's `d_name` says in a comment that the
  grammar does not permit it and that it does not bother to check, and this followed
  the leniency without meaning to. Found by putting `libiberty/testsuite/demangle-expected`
  at binutils' main branch to this reader: the two rows it refuses that this read.
  Refused now, under both styles; `_ZZ1fPiES_IvE`, with arguments, reads as before.
- **Itanium: an uppercase digit in a floating-point literal was read as its value.**
  `_Z1fILf3F800000EEvv` came back `void f<0x1p+0f>()`. The ABI says the digits are
  lowercase, no compiler writes them otherwise, and LLVM's demangler at its main branch
  refuses the name; 18.1 tests the digit with `isxdigit` and then subtracts `'a'`
  regardless, so it answers `0x1p-64f`, a wrong value rather than a refusal, and the
  two never agreed on such a name. Found by reading the diff of `ItaniumDemangle.h`
  between the copy this was measured against and main; the rest of that diff --
  `DF16b`, the N1169 fixed-point types, `_BitInt` as a substitution candidate, `Dy` and
  `sy` pack indexing, `__alloc_token_` -- this already read, and every row of
  libcxxabi's `DemangleTestCases.inc` at main that is not commented out is in the
  corpus and holds. Refused now, under both styles.
- **MSVC: a wide string literal with more characters than its declared length was read
  as one of the strings it might have meant.** `??_C@_1K@...@?$AAh?$AAe?$AAl?$AAl?$AAo?$AA?$AA@`
  declares ten bytes and writes twelve, and came back `L"hell\0"`; four declared bytes
  over `texx` came back `L"txx"`. Neither is a string a compiler wrote -- a declared
  length is only shorter than what was written when the name is malformed -- and the
  reference's own `demangleStringLiteral` at LLVM's main branch refuses the character it
  runs out of declared bytes before, where 18.1 counted past zero. Found by putting
  LLVM's `llvm/test/Demangle/invalid-manglings.test` at main to this reader. The names
  are refused now; a declared length that lands exactly on the last character written
  still drops it as the terminator, and a longer one is still read as truncated.
- **MSVC: every form of an `auto` non-type template argument, and a template name
  recorded behind `$1`.** LLVM's own `llvm/test/Demangle/ms-*.test` at its main branch,
  706 checks, put to this reader: four of the fifteen that did not hold were the tests'
  own trailing junk and whitespace, and eleven were two things. `$M <type> <nttp>`, an
  argument declared `auto`, is followed by any form an argument takes, written without
  its `$` -- an integer, a symbol's address, a pointer to member -- and this read the
  integer form alone; `AutoNTTPClass<&int i>` and `AutoNTTPClass<{public: void __cdecl
  M::f(void), 0}>` now read as LLVM main spells them, llvm-undname 18 refusing every
  one. And the reference memorises the unqualified name of a symbol read behind `$1`
  once the symbol is read, which for a template name records what a symbol's own
  template name is otherwise the one exception to: `?Zoo@@3U?$Foo@$1??$x@H@@3HA$1?1@3HA@@A`
  is `struct Foo<&int x<int>, &int x<int>> Zoo`, its `?1` the `x<int>` the first
  argument read, and this refused it.
- **D: the Mach-O underscore.** LDC on macOS writes the same `_D` names as everywhere
  else, and the linker puts a leading underscore on every symbol, so `nm` shows
  `__D4test3fooFZv`; this refused it. GNU `c++filt --format=dlang -_` strips one and
  reads it, and so does this now, `__Dmain` included. The same question asked of every
  scheme a Mach-O symbol table can hold: Itanium and Rust already took the underscore
  off, Swift and D did not.
- **Swift: the Mach-O underscore on every prefix.** A Mach-O symbol table carries one
  more leading underscore than the compiler wrote, and `swift-demangle` strips exactly
  one from a name that opens with two before reading it. This read `_$s` and `_$S`,
  which the prefix table lists in their own right, and refused the rest: a Swift 4
  `_T0` symbol off a macOS binary, `__T04demo5PointVMn`, and the Swift 3 `__TtC...`
  form. Every prefix now takes the underscore, and `___T0` -- two more than the
  compiler wrote -- is still not a name. Found asking, after the Homebrew bottles, what
  else a Mach-O symbol table does to a name.
- **Itanium: Apple's clang counts an undeduced `auto` as a substitution candidate.**
  The ABI leaves builtin types out of the substitution table, and GCC and upstream clang
  leave `auto` out with them; Clang through 6.0 counted an undeduced `auto` by
  accident -- `isTypeSubstitutable` in ItaniumMangle.cpp says so, and
  `-fclang-abi-compat=6` still does -- and Apple's clang has kept that rule in every
  version since, so every `S<n>_` after a deduced return type in a Mach-O symbol is one
  higher than anything else would write. Read by the common rule, such a name resolves
  its back-references to the wrong entries. Found by putting the Homebrew bottles of
  Boost, folly, Abseil, protobuf, Poco, fmt, TBB, ceres, ICU and glog -- 108,839 Mach-O
  symbols -- to `llvm-cxxfilt` and `c++filt`: of the 17,310 carrying a `Da`, 2,300 were
  refused with a back-reference past the table, by this and by both references, and
  under Apple's rule every one of them reads and none stops reading; 6,385 more read
  differently under the two rules, and the common one had been giving a plausible
  wrong declaration -- `basic_string_view<char, ParentNameQuery::char_traits<char>>`
  for protobuf's `FindNestedSymbol`, whose second parameter is `absl::string_view`.
  Checked by compiling the shape with clang 18 under both settings, and against
  upstream clang 18 targeting `arm64-apple-darwin`, which writes the common numbering:
  the rule is Apple's fork's, not the platform's. `ItaniumOptions.undeduced_auto_substitution`
  chooses; left to itself, a name with the Mach-O underscore, `__Z...`, is read by
  Apple's rule and a bare `_Z...` by everyone else's, and a name whose back-references
  run past the table under one rule is read again under the other. Neither reference
  reads any of these names correctly.
- **MSVC: a spelling wider than eight times its name.** The rendered result is bounded
  relative to the name as well as absolutely, because a back-reference is two characters
  standing for a whole rendered type and a name can be built whose spelling doubles at
  every level. The relative bound stood at eight times the name, and a compiler passes
  it: over 1,025,085 decorated names from LLVM, Boost, ITK, OpenCV and Qt the widest
  spelling is twelve times its name -- `std::_Iterator012<...>::operator=`, 188
  characters whose six `U32@`s each stand for a 200-character `std::pair` -- and 80 pass
  eight, every one refused, among them the cleanup-block variables inside such functions,
  `?dtor$0@?0??...@4HA`. The bound is thirty-two times now, still under `max_output`.
  Found in 471,881 names from the ITK 5.0, OpenCV 5, Qt 5.9, libzmq 4.3, leveldb and
  restbed NuGet packages, the largest MSVC sweep yet: with the bound moved, every name
  the reference reads is read the same here, the exceptions being what this refuses by
  policy -- 3,662 run-time-check data symbols, `$rtcFrameData`, `$rtcName$N` and
  `$rtcVarDesc` after a function's whole name, which the reference reads as the
  function -- and 155 `$initializer$` variables the reference misreads, taking the
  identifier's first letter for an operator code.
- **MSVC: a vcall thunk's calling convention.** `??_9C@@$B<slot>A<convention>`: after
  the slot the reference consumes one literal `A` and then reads a calling convention
  the way it reads any function's. This took the convention for a second literal `A`,
  which only ever matched `__cdecl`, so a 32-bit build's vcall thunks -- `__thiscall`,
  every one of them -- were refused. Found in the second batch of Boost 1.84's NuGet
  packages, seventeen more `boost_*-vc143` libraries with 23,340 names the first twelve
  had not: three of them are the vcall thunks of `boost::unit_test`'s observer and
  fixture classes, compiled for x86. With those, all 122,162 names the twenty-nine
  packages define that the reference reads are read the same here; every twentieth of
  them, every vcall thunk and ten of the hashed scopes are `tests/conformance/msvc-boost.txt`,
  and three deduced return types join `msvc-reference-defects.txt` with the STL
  declaration's spelling.
- **MSVC: a deduced return type, and a hashed name as a scope.** Boost 1.84's twelve
  `boost_*-vc143` NuGet packages define 98,822 decorated names, the first MSVC 14.3
  output put to this scheme after the LLVM release's. Two shapes were new. `?A_P` and
  `?A_T` where a return type goes are `auto` and `decltype(auto)`: a function declared
  with one and not yet defined, so the compiler had nothing to write but the keyword;
  `_P` and `_T` are types anywhere, so `$$QA_P` is `auto &&`. `llvm-undname` 18 refuses
  all 606 of them; LLVM's main branch reads them, and its spellings are the ones here,
  checked against a build of that branch. And `??@<hash>@`, a name too long for the
  linker and replaced by its MD5, was read only when it opened the whole symbol: a
  hashed *function* is still a scope, and 409 of Boost's names are a catch block's
  variable inside one, `` int `??@3ddba3124f25df6569f8c4db1b2c5f5c@'::`1'::catch$0 ``,
  which the reference has always spelled. With both, every one of the 98,822 that the
  reference reads is read the same here. The same build of LLVM's main branch over
  the 436,644 names of the Windows release found no name that the release and the
  branch spell differently.
- **Pre-Itanium C++: a thunk with a positive delta.** gcc 2.95's `make_thunk` writes
  `__thunk_<n>_` for a delta of zero or less and `__thunk_n<n>_` for a positive one,
  and the second form was refused. libiberty refuses it too, in its way: `gnu_special`
  steps past `__thunk_` before finding no digit, and `demangle_prefix` then reads what
  is left as a method, so `__thunk_n8_setInstance__Q26KParts8PartBaseP9KInstance` is
  `KParts::PartBase::n8_setInstance(KInstance *)` to it. It is the one form, 396
  times over, in the 56,347 names that Debian woody's KDE 2.2.2, kdebase, omniORB
  3.0.4, kchart, gtkmm 1.2, libsigc++, libxml++ and gcc 2.95.4's libstdc++ define --
  the first real gcc 2.95 output put to this scheme -- where the two part, and it now
  reads `virtual function thunk (delta:8) for KParts::PartBase::setInstance(KInstance *)`,
  the compiler's own naming being the authority on what the compiler wrote. 12,661 of
  those names, every thunk among them, are `tests/conformance/gnuv2-real-world.txt`.
- **Swift: a shared object's indirect symbolic references, read off the disk.** An
  indirect reference points at a pointer slot the loader fills, and in a file the slot
  holds zero with a `.rela.dyn` entry saying what goes there. `resolve.elf_image` now
  applies the three relocation kinds that need no other image -- `RELATIVE`, and
  `GLOB_DAT`/`ABS64` against a symbol the file defines -- and records, by slot, the
  symbol each remaining one would be filled from: `Image.imports`. A slot the loader
  would fill from another image is answered from that symbol's own name, because a
  descriptor's symbol *is* the context's mangling with a suffix: `$s4demo5PointVMn` is
  `4demo5PointV`, `$ss5ErrorMp` is `s5ErrorP` with the protocol letter put back, and a
  parent the walk reaches through such a slot stands where the walk would have gone on.
  Where the walk over the descriptors declines -- a type declared in an extension,
  whose parent is the extension descriptor; an opaque type descriptor, which has no
  name and is spelled by the declaration it belongs to, `$s4main1fQryFQOMQ` -- the
  symbol the image defines at that address is the fragment: `Image.symbols`, read from
  `.dynsym` and `.symtab` through the section headers, since the second is not loaded
  and holds the descriptors of `internal` types the first does not. The walk still
  comes first, because it is what a stripped image has left. Over the 6.1.2 runtime's
  29 libraries, 3,526 indirect references -- a third of all the typerefs holding a
  reference -- had come back empty, and 620 direct ones declined; 11 remain, none of
  them a name, and the typerefs that resolve end to end go from 2,936 to 7,071: 6,811
  spell exactly what the reference spells for the spliced-in form,
  and the other 260 are forms the reference cannot be given at all, because splicing a
  fragment into a name shifts the substitution indices and word substitutions around
  it -- each checked by hand to be the splice and not the reading.
- **Swift: an anonymous context spells as the runtime spells it.** The scope of a type
  declared inside a function is a descriptor with no name, and the walk declined it.
  The runtime's `_buildDemanglingForContext` names it "by its pointer identity", as
  `(unknown context at $<hex>)`, and so does the resolver now, writing the
  anonymous-context production `<parent> <identifier> y XZ` with the descriptor's
  virtual address -- `Testing.(unknown context at $16150c).FilterItem` reads as the
  reference reads the same fragment. A bound generic under one of these, `LockedState<()>
  .(unknown context at $5084e8)._Buffer`, is a name the reference text demangler
  refuses -- `demangleBoundGenericArgs` takes the context's first child for its parent,
  which for this kind is the identifier -- and the runtime's builder gives an anonymous
  context no arguments of its own; this follows the runtime, handing the list on to the
  enclosing type. That is also what the mangler wrote: one list per declaration.
- **Swift: a property-wrapped field's init accessor declares no generic parameters.**
  The reference's `nodeConsumesGenericArgs` lists `PropertyWrappedFieldInitAccessor`
  beside the backing initialiser and the init-from-projected-value; this library's copy
  of the list lacked it, so a bound generic declared inside one --
  `$s4main1SV1xSivpfF5InnerL_VySS_SiGD` -- took the outer argument list for the
  accessor, found nothing a bound generic can be made of, and refused. Found reading the
  reference's list line by line against ours.
- **Five more accept rules in `tools/enumerate.py`, from a ten-fold mutation draw.**
  `tools/mutate.py --count 200000` over two fresh seeds found seven divergences the
  gate's draw had not: five D names carrying the `NkM` this now reads and `c++filt`
  refuses; a pointer to member whose class is a function type, `MFivOE`, which the
  three implementations read three ways; a pack named outside any expansion, where
  they disagree by how many members they spell; a function returning a function, which
  GNU refuses and LLVM reads; and `sizeof...` over a pack a mutation had corrupted.
  None is a declaration, and each rule says why the reference's answer is not
  evidence. Both draws now come back clean, as the gate's does.
- **Swift: the whole 6.1.2 toolchain runtime, read against the reference.** Every
  symbol the 29 libraries a Swift toolchain ships define -- 135,492 of them, against
  48,368 from the 5.10 runtime the corpora were drawn from -- put to the reference built
  from source, and three things it read that this refused or spelled differently:
  - `Sch` is `Swift.TaskExecutor`, added to `StandardTypesMangling.def` with Swift 6.0's
    task executors and the one letter the concurrency table here lacked. Thirty names,
    `globalConcurrentExecutor` and `withTaskExecutorPreference` among them, were refused
    for it.
  - A bare `A_` names the twenty-seventh substitution. `demangleMultiSubstitutions`
    reaches `_` with its repeat count still `-1` and adds 27, so no digits means index
    26; this required the digits and refused the name. Thirty-six names, each a closure
    nested deep enough in a function with enough labelled parameters to have that many
    substitutions in play.
  - A propagated function's own name is demangled again through
    `demangleSymbolAsString(text)`, which prints with the struct's defaults -- and the
    one flag `swift-demangle` changes is sugar. So inside a name whose own types say
    `Swift.String?`, the propagated function says `Swift.Optional<Swift.String>`, and
    eighty-six specialisations in Foundation and the string-processing runtime spell it
    so. `SwiftOptions` gains `synthesize_sugar_on_types`, on by default as the tool has
    it, and the payload is printed with it off.
  And under `--simplified`, where the same 135,492 names went through the reference
  a second time, `ShortenThunk` reaches the three autodiff kinds the 217 vectors never
  showed: a derivative stops at the function it is of, a subset-parameters thunk at
  what it thunks, and a self-reordering thunk keeps its source type alone; the ` with
  <...>` a derivative ends in goes with `DisplayWhereClauses`. All 310 differentiable
  symbols in the runtime were spelled in full.
  The one name left is the extended-existential-shape defect the reference-defects
  corpus already pins, now with a fifth row: the shape over a constrained existential
  that FoundationEssentials ships. The D runtime (16,333 names) and the GNAT Ada runtime
  (11,237) were swept the same way against `c++filt` and read identically.
- **Itanium: a destructor's ABI tags.** `<ctor-dtor-name> [<abi-tags>]`: libc++ 18
  tags its destructors -- `~shared_ptr[abi:ne180100]`, the `_LIBCPP_HIDE_FROM_ABI`
  mark every member carries -- and the constructor's branch read the tags where the
  destructor's did not, so nine destructors in `libc++.a` were refused. Found by
  reading the static libraries of 46 C++ development packages Ubuntu 24.04 ships --
  libc++, libstdc++'s static and experimental archives, Boost, Abseil, Protobuf, gRPC,
  RocksDB, Cap'n Proto, Botan and the rest -- 109,606 symbols no library here carried,
  against both references. What is left over them is 74 names of the template-parameter
  rebinding the reference-defects corpus pins, `std::call_once` and Cap'n Proto's
  `kj::evalNow` lambdas, where this spells the parameter the header declares. OpenJDK
  21's 1,036 JNI native-method symbols read too.
- **MSVC: the LLVM 18.1.8 Windows release, all 436,644 of its decorated names.** The
  largest MSVC-mangled body this library has been put to, read against `llvm-undname`;
  four things it wrote that nothing here had seen:
  - A conversion operator may be a template: `??$?BU...@@` is `operator<A, B> T`, the
    type still read from the return slot and the arguments between the word and it.
    clangd's `LSPBinder` declares one and every lambda inside it names it as a scope,
    456 symbols, all refused.
  - A pointer to member as a template argument under multiple, virtual or unspecified
    inheritance -- `$H`, `$I`, `$J`, a function name and one to three offsets, and the
    data-member forms `$F` and `$G` with offsets alone -- spelled bracketed as the
    reference spells them, `{public: void __cdecl S::g(void), 4}`. clang writes one for
    every `filtered_decl_iterator<ObjCMethodDecl, &isClassMethod>`: 186 symbols.
  - A letter escape in a string literal: `?A` through `?Z` are 0xC1 through 0xDA and
    `?a` through `?z` 0xE1 through 0xFA, `demangleCharLiteral`'s two tables, where
    UTF-8 text lands. 34 literals.
  - A function type standing as a template argument inside the *return type* of a
    pointed-to function loses its calling convention -- `std::function<void (void)>
    (__cdecl *)(void)` -- because `PointerTypeNode::outputPre` prints its pointee under
    `OF_NoCallingConvention` and the flag reaches everything in the return type; the
    same argument in the parameter list keeps it. 123 callback pointers.
  What is left is the 91 MD5-hashed names both hand back, one name past the output
  bound, six local statics carrying a `.0`-style suffix -- the reference reads any
  trailing text as nothing, `?x@@3HAjunk` as `int x`, which is not followed -- and one
  `?filt$0` exception-filter name both hand back. Every other name reads as the
  reference reads it, including the template names a back-reference reaches again,
  which `memorizeIdentifier` records rendered with its default flags: a convention a
  pointer's return type dropped comes back in a parameter, and one under a pointer
  inside the recorded name stays dropped.
- **D: `return scope`, written return first.** DMD 2.104 began writing `Nk` ahead of
  the `M` for a `return scope` parameter, and libiberty -- which reads `M` then `Nk`
  and nothing else -- refuses every function the LDC 1.40 runtime declares with one:
  766 of its 16,197 symbols. D's own `core.demangle`, built here from the LDC
  distribution as a second reference, reads both orders and spells this one `return
  scope`; every one of the 766 now reads the way it spells them, the rest of the LDC
  runtime reading exactly as `c++filt --format=dlang` does. What it still refuses is
  the 35 nested functions whose `this` is followed by a back reference to their type,
  which libiberty refuses and `core.demangle` spells as a variable.
- **Itanium: two shapes from the Swift toolchain's own C++.** The 6.1.2 toolchain's
  `swift-frontend`, `liblldb`, `libsourcekitdInProc` and the sanitizer runtimes define
  185,532 symbols no library swept here before, built by Swift's clang 17 fork; put to
  both references, two things this got wrong:
  - A clone suffix directly after a local entity -- `_ZZ1fvE1x.0`, a local static the
    optimiser copied, seven of them in clang's driver -- was read as the entity's
    signature and refused. The local name now stops at the dot as it stops at `E`,
    and `parse` picks the suffix up: `f()::x (.0)`. c++filt refuses these.
  - Under the gnu style, an `L_Z <encoding> E` inside the enclosing function's template
    arguments spent the return-type decision `local_name` had made for the enclosing
    function: `f<int h<int>()>()::{lambda()#1}` came out as `int f<h<int>()>()::...`,
    the embedded name stripped and the enclosing one kept. The embedded encoding is a
    whole name and is spelled as one, and the decision is put back for the function
    it was about. Eight names, all `_Iter_comp_iter` over a lambda in
    `reversePathSortedFilenames`.
  What is left over those symbols is the template-parameter rebinding both references
  share (`_Prepare_execution` and the `ArrayRefView` lambdas, where c++filt agrees with
  this), c++filt's refusal of a 1,605-character `std::variant` return type, and a
  `const T&` over a pack holding a function type, which the two references spell two
  ways against their own `int (&)() const` for the same type written out; the
  enumerate accept rule for a qualified substitution now covers a qualified template
  parameter too.
- **The old `sr <type> <name>` form g++ still writes, and the numbering it counts by.**
  `decltype(A::baz<T> + t)` compiled with g++ 13 is `_Z1kIiEDTplsr1A3bazIT_Efp_ES1_`:
  the pre-2009 unresolved-name production, a complete class type and then a member,
  where Clang writes `sr1AE3bazIT_E` with the modern grammar's `E`. The letters also
  open the modern form's list of qualifier levels, and that reading can run on past
  the `sr` before anything refuses it, so the name is now read the way libiberty's
  `d_unresolved_name` reads it: the modern way first, and the whole name again the old
  way when that fails. The nested shapes, `srN1A1B1CIT_EE1w` and `srNSt2myIiE...`,
  which the modern grammar cannot read at all, read as the nested-name type they are.
  Every one of these was refused before, by this library and by `llvm-cxxfilt` 18 and
  20 alike; `c++filt` reads them all, and now so does this, back references included.
  The same probing found that g++ records the scope of a modern `srN T_ 3foo E` as a
  substitution and Clang does not, so a back reference written after it names one
  entry apart under the two compilers, and neither reference reads the other
  compiler's name right. A new option, `gnu_unresolved_scope_substitution`, on in the
  gnu style, counts as g++ and `c++filt` do; the default counts as the ABI, Clang and
  `llvm-cxxfilt` do.
- **An empty pack is an empty entry to `c++filt`, and an expansion over one inside a
  type's argument list was not dropped.** `std::thread::thread<F, Args...>` with no
  arguments is `_ZNSt6threadC1IZ4mainEUlvE_JEvEEOT_DpOT0_`, in every program that
  starts a thread on a no-argument callable, and `c++filt` spells it
  `thread<main::{lambda()#1}, , void>`: what the pack expands to, which is nothing, and
  the comma kept -- in every comma-separated list, a parameter list and a call's
  arguments included, with the empty entries at the end of a list dropped. A new
  option, `gnu_empty_pack_spelling`, on in the gnu style, prints it that way. Under
  both styles, a `Dp` expansion over an empty pack inside a *type's* argument list was
  dropped only when written `J E`: `1AIDpT_T0_E` over an empty `T_` spelled `A<, int>`
  where llvm-cxxfilt prints `A<int>`.
- **A closure with a class parameter named its own destructor after itself.**
  `_ZN1AUlN1XEE_D1Ev` came back `A::'lambda'(X)::~'lambda'(X)()`, where llvm-cxxfilt
  prints `~()`: reading the parameter type cleared the note that the scope has no
  name to repeat. Under the gnu style, a constructor or destructor of a closure or
  unnamed type is now named as libiberty names it, after the last source name read,
  `A::{unnamed type#1}::~A()` and ICU's `MicroProps::{unnamed type#1}::~MicroProps()`;
  and a function type's exception specification comes before its qualifiers,
  `void (A::*)() noexcept const &`, under a new option `gnu_exception_spec_first`,
  which libstdc++ 13's `<chrono>` ships in every `time_zone` sort. Both from the same
  archive sweep.
- **A guard variable, TLS routine or reference temporary for a static inside a lambda
  lost the `const` of the lambda's call operator.** `_ZGVZZN1A1fEvENKUlvE_clEvE1y`
  came back `guard variable for A::f()::'lambda'()::operator()()::y`. The special
  name's object takes no signature, and the flag that says so was left set while the
  object's enclosing function was read -- a whole encoding, and here one holding a
  local name of its own, which then took no signature either and had it read back
  around it with no qualifiers to put on it. Found in the static archives of an
  Ubuntu 24.04 box, where every `static` inside a lambda inside a member function has
  one. With it, `c++filt`'s numbering of a reference temporary under the gnu style,
  `reference temporary #0 for`.
- **An Objective-C protocol qualifier under the gnu style.** GNU c++filt prints
  `objcproto3Bar` as it prints any vendor qualifier, after the type --
  `objc_object objcproto3Bar*` -- where llvm-cxxfilt writes `id<Bar>`; the gnu style
  wrote the latter. A new option, `gnu_objc_protocol_spelling`, on in the gnu style,
  prints c++filt's. Found by compiling Objective-C++ with Clang 18 and reading every
  symbol through both references.
- **An argument pack written `I <template-arg>* E`.** The form g++ wrote for a pack
  under `-fabi-version` 2 through 5, the default of GCC 3.4 through 4.9, and still
  writes as a compatibility alias beside the `J` form when asked for those versions:
  `_Z1fIIicEEvDpT_` beside `_Z1fIJicEEvDpT_`. Nothing else that stands where an
  argument does begins with `I`; libiberty reads the two alike, `llvm-cxxfilt` 18
  and 20 refuse the older, and this refused it too. Binaries built by those
  compilers are still in service, and now read.
- **Two more reference defects, from libstdc++'s `<format>`.** Compiled by Clang 18
  from any program that formats a double, `__formatter_fp::_S_resize_and_overwrite`'s
  `basic_string<C>&` parameter is a back reference to the `T_` entry the enclosing
  `format<double>` signature made, which is `char` under the function's own
  arguments; llvm-cxxfilt 18 and 20 print `basic_string<double>&`, a type libstdc++
  does not instantiate. And g++ 13 writes
  `basic_format_arg::_M_visit`'s `Visitor&&` parameter as a back reference to the
  closure type it is instantiated over, and llvm-cxxfilt 18 and 20 resolve it to the
  closure's own `auto`, printing a parameter `auto&&` that no declaration has -- the
  member_template_lambda defect again, in a name every program that calls
  `std::format` carries. `c++filt` and this print the closure. Pinned in
  `tests/conformance/itanium-reference-defects.txt`.
- **MSVC: a pointer to a member whose type is an array.** `PEQA@@Y03H` is a pointer to
  a member of `A` of type `int[4]`, `int (A::*)[4]`; this wrote `int A::*[4]`, an array
  of pointers to member, because the array's renderer bracketed a declarator it could
  see opened with `*` or `&` and `A::*` opens with the owner's name. Compiled by Clang
  18 for the MSVC target from `int (A::*)[sizeof(T)]`, and read by `llvm-undname` as
  it is now read here.
- **A `>` inside a template argument list, and four more of `llvm-cxxfilt`'s
  brackets.** `BinaryExpr::printLeft` wraps a `>` or `>>` that stands inside an
  argument list with no bracket yet opened round it, so it cannot be read as the end
  of the list: `(1 > 0) && true`, `(1 >> 2) == 3`, `1 ? (2 > 3) : 4`. This wrapped one
  only at the top of the argument, so `enable_if<(N > 0) && C>` came out
  `N > 0 && C`, with the `>` bare inside the angle brackets. Every bracket a construct
  opens ends the rule inside it and braces do not, which is what the reference does.
  With it: `sizeof`, `alignof`, `noexcept`, `new` and `delete` are unary to that
  printer and bracketed as the operand of anything as tight, `!(sizeof (int))` and
  `(delete fp).m`, where this left them primary; a fold's pack is printed once per
  member when the pattern names a pack, `((sizeof (int), sizeof (char)) + ...)`, where
  this spelled the pattern once with the whole pack inside it; and a subscript's
  object is a `d_print_subexpr` position under the gnu style, `(1)[...]`. The same
  probing found that `llvm-cxxfilt` 18 and 20 give `/` the precedence of an
  assignment, so `(sizeof(T) + 1) / 2` prints there as `sizeof (int) + 1 / 2`, a
  different expression; this brackets by the precedence `/` has, as `c++filt` does,
  and the name joins `tests/conformance/itanium-reference-defects.txt` with its
  source. One spacing rule too: a pointer to a member whose type is an array is
  `int(A::*) [3]` to llvm-cxxfilt, its `(` straight after the member type where a
  plain pointer to the same array is `int (*) [3]`; this spaced both.
- **A pack expansion in an expression lost its dots, or its members.** `sp <expression>`
  tested the *scope* for a pack and, finding one, spelled the pattern once as it stood.
  So `decltype(g(t...))`, which both compilers write as `cl 1g sp fp_ E`, came back
  `decltype(g(fp))` -- the dots gone -- and a pattern that names the pack,
  `decltype(g(static_cast<T>(t)...))`, came back `static_cast<int, char>(fp)`, a cast
  of a kind C++ has not, where both references print `static_cast<int>(fp),
  static_cast<char>(fp)`. The pattern is now read as `Dp` reads a type pattern: once
  per member when it names a pack, and `x...` when it names none, whatever the scope
  holds. Every name was compiled with g++ 13 and Clang 18. Neither the corpora nor a
  machine-wide sweep had a `decltype` of this shape in it, which is how a form this
  common went unread.
- **`new T{}` and `new T()`.** Both compilers write a braced new-initialiser as
  `il <expression>* E` after the type, a form the ABI grammar does not have, libiberty
  reads and `llvm-cxxfilt` refuses; this refused it too and now reads it, `new int{fp}`.
  `new T()` is `pi E`, which `llvm-cxxfilt` 18 and 20 read and print as `new int`, the
  expression that does not value-initialise; this prints the brackets, as `c++filt`
  does, and the name joins `tests/conformance/itanium-reference-defects.txt` with its
  source.
- **Two more `c++filt` operand rules under the gnu style**, and two more after them:
  the operand of a `cv` cast is printed by kind, `(int){parm#1}` and `(int)x` bare,
  `(int)({parm#1}+{parm#1})` bracketed, where this bracketed every one; and a call
  whose callee is an encoding with a function type, `decltype(h(t))` with `h` resolved,
  prints the callee by name alone -- `h({parm#1})`, `A::s({parm#1})` -- as libiberty
  does, "function call used in an expression should not have printed types of the
  function arguments", bracketed when the name is not a plain one: `(h<int>)`,
  `(A::s const)`, `(h()::x)`, `(operator+)`. This printed the whole declaration in
  brackets, `(h(int))({parm#1})`. A `>` expression is
  bracketed wherever it stands, not only at the top of a template argument -- libiberty
  wraps it "so that it does not get confused with the '>' which ends the template
  parameters" and does so in a `decltype` too, `decltype (({parm#1}>{parm#1}))`, on
  top of whatever brackets its position earns -- while a `>>` at the top of a template
  argument stands bare, `f<(1)>>(2)>`, where this bracketed it. And an operator name
  under an `sr` scope is a qualified name and so a plain operand, `&A::operator&`, where
  this bracketed it as it does the unqualified `&(operator&)`; template arguments
  make it a template-id and bracket it again. Compiled from `decltype(&T::operator&)`
  by both g++ 13 and Clang 18, so a real shape, and read wrongly under the gnu style
  since the style existed.
- **What the second and third mutation draws found.** The gate stood at zero on its
  pinned draw; `--seed 2` and `--seed 3`, 20,000 mutants each, reported twelve
  divergences, six of them this library's. D: a scope's `M` modifiers were read under
  the type rule, so `MxxF` spelled `foo() const const.bar()` where the reference refuses
  the second `x` as it does on a symbol's own `this`; a digit after a path was handed
  back to whatever came next when the component it opened did not parse, so
  `VE3foo3bar42Z` read `42` as an old-style bare value where `dlang_symbol_name_p` makes
  it a component and the name fails; and a one-character symbol argument in the older
  form, `S1i`, had its `1` taken for a length and was refused. Itanium: a lambda
  signature with no parameter types, `UlE_`, read as a closure where `<parameter type>+`
  needs the `v`; a vendor extended type read a full template argument list where
  `llvm-cxxfilt` reads exactly one type and spells it as a call, so `u7__decayIllE`
  came back `__decay(long, long)` for a name both references refuse; and a constructor
  or destructor scoped by a conversion operator repeated the operator's name, where
  `llvm-cxxfilt` prints `A::operator int::~()` because the operator has none to repeat.
  Three more came out once those were fixed and the draws re-run: a D compiler scope
  `__S<n>` was skipped and then anything allowed after it, where `dlang_identifier`
  reads the next identifier there and then, so `_D8demangle4mainFZ4__S1xi` spelled
  `demangle.main()` with the `xi` as its type; a D delegate's back reference was
  resolved as any type, where `dlang_type_backref` reads a function type at the target,
  so a mutant of a `std.regex` symbol spelled `real delegate*`; and a vendor extended
  operator, `v <digit> <source-name>`, is the same node as a conversion operator to
  `llvm-cxxfilt` and has no base name for a constructor to repeat either. Draws four to
  six added six: a D back reference to an anonymous component dropped its slot, where
  `dlang_symbol_backref` appends nothing and the `.` is written all the same, so
  `_D1a0Qb1ci` is `a..c`; an array literal's elements were spelled as the element type,
  `[false, true]`, where `dlang_parse_arrayliteral` reads each value untyped and the
  reference writes `[0, 1]`; a template instance named by the anonymous `0` spelled
  `!()` where `dlang_parse_template` refuses it; a function type after a literal `0` was
  read as that component's scope, `a.().b`, where `dlang_parse_qualified` steps past a
  `0` without reading one; an Itanium module initializer with no module, `_ZGI`, spelled
  `initializer for module ` with nothing after it; and a literal whose value was not a
  number, `Li4JE`, was spelled `4J`. And in the GNU style, the object of a `.` or `->`
  is bracketed like any other operand -- `(a->ua).i`, `({parm#1}()).i` -- where this
  printed it bare; `c++filt` runs it through `d_print_subexpr` as it does a binary
  operator's operands, and reached through a name only `c++filt` reads, the spelling
  holds for every chained member access. Draws seven and eight, at 60,000 mutants each,
  added six more: a pack expansion whose pattern names no pack -- or reaches one only
  through an inner expansion, which consumes it -- dropped its dots when the enclosing
  template had a pack, where `ParameterPackExpansion::printLeft` prints the child and
  then the `...` whatever is in scope, so `DpPFvDpT_E` is `void (*)(int, char)...`; a
  constructor or destructor scoped by a constructor, destructor, closure, unnamed type,
  structured binding or literal operator repeated a name `CtorDtorName` has none of, so
  `_ZN1AD1IiED0Ev` is `A::~A<int>::~()`; a structured binding with no names, `DCE`,
  spelled `[]`; template arguments after a name that already carries them,
  `_Z1fN1AIiEIcEE` and through a back reference `_Z1fN1AIiEENS0_IcEE`, spelled
  `A<int><char>` where `<template-prefix>` names a template and `llvm-cxxfilt` refuses
  both; an abbreviation with template arguments as a function's own name, `_ZSbIwEvS_`,
  was entered in the substitution table as an `<unscoped-template-name>`, which `Sb` is
  not, shifting every later back reference; and in D, the parameters a component carries
  inside a *type's* name are its scope whenever they parse, with the `this` modifiers
  left out as `dlang_parse_qualified`'s `suffix_modifiers` leaves them, where asking for
  a component to follow handed a `std.utf` struct's parameters to the enclosing
  function's list. Three accept rules record the references' side: Clang 18 makes
  `_BitInt` a substitution candidate and every shipped reference refuses the result;
  `llvm-cxxfilt` 20 reads `cp` calls and a template parameter inside a constrained
  parameter declaration exactly as this does where 18 refuses; and `llvm-undname` drops
  the qualifier from an array element in a variable's type that it prints in a
  parameter's. Draws nine and ten added six: a special name's local entity -- `GV`,
  `TH`, `TW`, `GR` -- took a function type after it, so `_ZGVZ1fvE1gv` was a guard
  variable for a function, where `parseSpecialName` reads an `<object name>` and returns;
  a requires-clause with no template arguments before it spelled `j<>`; `fp` with no `_`
  read as a parameter, and `fpK_`, a qualified one, was refused; the explicit object
  marker `H` in a nested name read as a type put `this` on the parameters of the
  function the type belonged to; and MSVC's `$$C` twice in a row on an array element was
  folded into one where `llvm-undname` refuses it. One more accept rule: both references
  resolving a substitution-table entry made under one local function's template scope to
  that scope's argument where a mutant reads it under another's, the `insort` defect the
  reference-defects corpus records. Draws eleven to fourteen added four: a `bool`
  literal whose value was neither `0` nor `1`, `Lb6E`, was spelled `true` where
  `llvm-cxxfilt` refuses it; an expression argument to a vendor extended expression was
  bracketed as it is inside `<...>`, so Clang's own `__uuidof` test symbol came out
  `__uuidof((HasMember >> member))` where a call's argument takes no bracket; under the
  GNU style a functional cast of a braced list, `cv1AilLi1ELi2EE`, was `(A)({1, 2})`
  where `d_print_comp` writes `(A){1, 2}`; and a D `__postblitMFZ` anywhere but last in
  a name was left as `__postblit()`, where `dlang_lname` matches the thirteen characters
  as one thing wherever they stand. The same draws reached the recorded-parameter defect
  from its other side -- `llvm-cxxfilt` spelling a closure's own `auto` as the enclosing
  template's argument, `'lambda'(int)` for `[](auto x)` inside `S::g<int>` -- and
  following it turned two shipped lambdas into the wrong declaration before the reduced
  source, compiled by both g++ 13.3.0 and clang++ 18.1.3, settled it the way ROADMAP
  heading 0 already had: four shapes of it are now in
  `tests/conformance/itanium-reference-defects.txt`, from
  `tools/corpus_sources/reference_defects/member_template_lambda.cpp`, and the accept
  rule for a back reference read across two local scopes already covered the shape. Two
  more accept rules record the references' side: both reference tools split their input
  on a space, a bracket, a `+` or a `-` before demangling anything, so a name carrying
  one reaches neither demangler whole; and a `char` array in a braced initialiser, `char
  [6]{(char)72, (char)101, ...}` to both, is the string it spells here. Draws fifteen to
  eighteen, at 60,000 mutants each, added three: the friend marker `F` goes before the
  internal-linkage `L`, not after, as `parseUnqualifiedName` consumes them, so
  `_ZN1ALF3fooEv` is refused where it read `A::friend foo()`; a conversion operator
  whose type ran ahead of arguments that never came, `_Zcv1BIRT_E`, kept the provisional
  `operator B<auto&>` where both references refuse it; and a D back reference into a
  digit run stopped at the first `0` and read an anonymous component, where
  `dlang_symbol_backref` reads the whole run as the length and refuses the overrun. Four
  more accept rules: `sy`, the C++26 pack-index expression Clang writes and neither
  shipped `llvm-cxxfilt` reads; the `LZ` external name that only `c++filt` reads, on a
  name it refuses for another reason; a back reference after a `_BitInt`, which the two
  sides count differently; and an MSVC member pointer whose two qualifier letters a
  mutant set apart, where `llvm-undname` keeps one and this keeps both -- clang-cl
  writes them alike. Draws nineteen to twenty-two added three: a template parameter
  declaration inside an argument list qualifies the argument after it, and a list ending
  on one, `ITyE`, is refused as `llvm-cxxfilt` refuses it, where this read `unary<>`; a
  requires-clause has no place inside a nested name, and
  `_ZN4llvm12_GLOBAL__N_1L1UQ13_SuperRegsSetE` is refused where this read the clause
  between two components and threw it away; and a D back reference reads a plain
  identifier at its target, as `dlang_symbol_backref` does, so a target whose body is a
  template instance is spelled as it stands rather than read as the template. Draws
  twenty-three to twenty-six added four: an Objective-C protocol is a source name inside
  its `objcproto` qualifier, read as `parseBareSourceName` reads it, so `objcproto15` --
  a length with nothing after it -- is refused where this spelled `id<15>`; a D compiler
  scope `__S<n>` is followed by an identifier with a length, and a `0` there is refused
  as `dlang_identifier` refuses it rather than skipped as the anonymous component; a D
  symbol argument in the `_D` form needs its type or its `Z`, as `dlang_parse_mangle`
  does, so a length-bounded region that is a qualified name and nothing more is spelled
  as it stands; and the `_D` form needs a symbol name after the prefix at all, so
  `S_DaZv` is refused where it spelled an empty argument. One accept rule: qualifiers
  before a function type out of the ABI's order or repeated, `KV` and `VKK`, which no
  compiler writes and the three implementations spell three ways. Draws twenty-seven to
  thirty added one, found with an instrumented build of libiberty's own source: a
  length-prefixed D template body is read against the whole of what remains and its
  length checked afterwards, as `dlang_parse_template` does, where this bounded the body
  first -- on a mutant of `demangle.fn!(sym, val("null"))` the reference reads `sym`
  greedily as a nested function whose parameter list runs fifty-six characters past the
  body, then refuses the name at the `v` that follows, and the bound had let the greedy
  reading fail, be put back, and the name read. One accept rule: `parseFunctionType`
  steps over a `v` wherever it stands among a function type's parameters, `int (*)(int)`
  for `PFiivE`, where `c++filt` and this spell the `void` that is written. Draws
  thirty-three to thirty-eight added two: a pre-Itanium virtual table whose class count
  is larger than what remains, `_vt.6i`, is `i virtual table` -- `gnu_special`'s `break`
  on a too-large count leaves only the `switch`, and what follows is the next piece of
  the name -- where leaving the whole loop here handed the `i` to the caller as a
  parameter list, ` virtual table(int)`; and a D symbol argument whose last component is
  anonymous takes its type as the symbol's own and spells nothing for it, as a whole
  symbol already did, where `mangled_symbol` spelled `reserveNoSync(ulong)` for a
  `core.internal.gc` mutant the reference spells `reserveNoSync`. A gnuv2 draw of
  200,000 found the accept rule for the reference's second argument list after an
  ellipsis blind to a class name with an unbalanced `<` in it, which the rule's
  template-argument stripper took for a group and removed to the end. The remaining
  divergences are the references': `llvm-cxxfilt` resolving a generic lambda's
  substituted parameter to `auto` where the specialisation says `int`, recorded already
  in `tests/conformance/itanium-reference-defects.txt` and now an accept rule in
  `tools/enumerate.py`, and libiberty reading D names whose template arguments end with
  the name.
- **Itanium, gnu style: a template argument list's requires-clause is printed.**
  `I ... Q <constraint> E` on the function's own arguments: `llvm-cxxfilt` prints
  nothing for it, and `c++filt` prints it after the parameters with the arguments bound,
  `void f<int>(int) requires C<int>`, after the encoding's own clause where both are
  present. This printed nothing under both styles, which was the one name short in the
  purpose-built gnu corpus -- `modern::measured`, pinned as a reference divergence
  that was not one. The corpus is **311 / 311**.
- **Itanium, gnu style: four more of c++filt's spellings.** A comma expression as a
  template argument is any binary operator to it, `enable_if<(4u),(4), void>` with
  nothing round the whole; a member with template arguments is a template, not a name,
  and bracketed, `{parm#1}.(f<int>)`; `delete`'s operand is bracketed by kind, `delete
  (4)`; and `d_source_name` takes any of the three markers assemblers have used between
  `_GLOBAL_` and the `N` of an anonymous namespace. The llvm style keeps llvm-cxxfilt's
  spelling of each. From the same draw.
- **Itanium, gnu style: a fold's pack operand and a designated initialiser as c++filt
  writes them.** `d_print_comp` prints a fold's pack operand through `d_print_subexpr`
  like any operand and writes no ellipsis of its own, `((0)+...+(int))` where this
  wrote llvm-cxxfilt's `(int...)`; and a designated initialiser is `.n=(42)`, no spaces
  round the `=` and the value bracketed by kind, where this wrote `.n = 42` under both
  styles. Both from the same gnu-primary draw.
- **Itanium, gnu style: `sizeof...` is a number.** `d_print_comp` does not print the
  operator at all: for `sZ` it prints the length of the pack the parameter is bound to,
  0 for anything else, and for `sP` the argument count with expansions counted by their
  members, so `X<2>` and `decltype (0)` where `llvm-cxxfilt` -- and this, under both
  styles -- spells `sizeof...(int, char)`. Found by a gnu-primary mutation draw, which
  had never been run: the gnu style was compared only inside the llvm-oriented accept
  rules, on a libcxxabi vector the gnu corpus does not carry.
- **Itanium, gnu style: no space before a declarator group after a `*`.**
  `d_print_function_type` writes the space before a group's `(` unless the last
  character printed is `(` or `*`, so a pointer to a function returning a pointer to a
  function is `void (*(*)())()` to `c++filt` and `void (* (*)())()` to `llvm-cxxfilt`,
  and a `&` keeps its space either way. This printed llvm-cxxfilt's spacing under both
  styles. Found on Skia's `VulkanWindowContext` constructor by the same gnu-style
  sweep, which now agrees with `c++filt` on every name both read but the three
  `_Prepare_execution` names the reference-defects corpus settles.
- **Itanium: the old form of `sr` that g++ still writes.** `sr <type>
  <unqualified-name>`, the production the ABI had before the `<unresolved-name>` forms,
  takes a complete type where the modern grammar allows only a template parameter, a
  decltype or a substitution. libstdc++ ships it in `std::__copy_move_a1`'s return type,
  `srSt23__is_random_access_iterIT0_...E7__valueE` -- sixteen symbols on one Ubuntu
  24.04 machine, which `llvm-cxxfilt` 18 and 20 refuse and this refused with them.
  libiberty's `d_expression_1` reads `sr` as `cplus_demangle_type` and then
  `d_unqualified_name`, and `St` followed by a name has no other reading, so that is the
  reading now; the sixteen match `c++filt` byte for byte, back references included.
  Found by sweeping every Itanium symbol on the machine in the gnu style, which had
  only ever been swept in the llvm one.
- **Itanium: a vector's size and element as the compilers write them.** Clang writes a
  dependent size with no underscore before it, `Dv <expression> _ <type>` -- its
  `mangleType` for a `DependentSizedExtVectorType` is `Out << "Dv";
  mangleExpression(Size); Out << '_'` -- and emits `_Z1gILi2EEvDvmlT_Li4E_i` for
  `template <int N> void g(int __attribute__((vector_size(N * 4))))`. This read only the
  ABI text's `Dv _ <expression> _ <type>`, which is what `c++filt` reads and
  `llvm-cxxfilt` refuses, and refused a symbol clang++ 18.1.3 emits; both forms are
  read now, `int vector[2 * 4]` as `llvm-cxxfilt` spells it. And AltiVec's `__vector
  pixel` is `Dv <number> _ p`, a `p` where the element type would be -- `_Z1hDv8_p` for
  `void h(__vector pixel)` -- which was refused as an unknown type code and is `pixel
  vector[8]`. Found by asking `llvm-cxxfilt --types` about the bare types the new
  `types` job refuses.
- **Itanium, gnu style: a vector dimension is a number.** `d_vector_type` reads it with
  `d_number` and prints the value, so `Dv07_b` is `bool __vector(7)`; this printed the
  digits as written, `__vector(07)`, which is what both references do for an array
  bound and neither does here. Found by the `types` job above; no compiler writes a
  leading zero.
- **Itanium: a floating-point literal is spelled the way each reference spells it.**
  `L <d|e|f> <hex> E` carries the value's bytes, and this printed them as they stood
  after the type -- `(double)4048f5c28f5c28f6` -- in both styles, which is neither
  `llvm-cxxfilt`'s `0x1.8f5c28f5c28f6p+5` nor `c++filt`'s `(double)[4048f5c28f5c28f6]`,
  on a shape C++20 puts in ordinary names. No conformance corpus had one. The llvm style
  now decodes the value and prints it as glibc's `%a` does, `f` after a float and `L`
  after a long double, with the x87 extended format's own rules -- the top four bits of
  the mantissa as the leading digit, `0x8p-3L` for `1.0L`, NaN for an integer bit clear
  under a set exponent -- checked against `llvm-cxxfilt` 18 over 4,580 random and
  boundary values; the IEEE quad follows glibc's `ldbl-128` printer, which no reference
  here can confirm. The GNU style brackets the hex. A literal of the wrong width or
  with a character that is not a hex digit is refused in both styles, as `llvm-cxxfilt`
  refuses it; `c++filt` brackets anything.
- **D: two shapes the grammar admits and the reference reads were refused.** A
  length-prefixed identifier opening on `__T` was tried as a template instance whatever
  its length, and refused when the body did not parse; `dlang_identifier` tries the
  template grammar only from five characters, so `_D4main3__TFZv` is `main.__T()`. And a
  path whose last component carries a parameter list may be followed by the artificial
  symbol's `Z` rather than a return type -- `_D QualifiedName Z` -- so `_D4main3fooFZZ`
  is `main.foo()`; reading a return type there refused it. Both came out of
  `--refusals` over 20,000 D mutants, with what else it reported pinned as refusals:
  `dlang_type`'s `G` arm and `dlang_parse_real`'s exponent both count digits and settle
  for none, and `dlang_template_args` returns at the end of the name as readily as at a
  `Z`.
- **Swift: six node kinds this demangler produced were not counted as contexts, so a
  descriptor or a thunk over one of them refused the name.** `CONTEXT_KINDS` is the
  reference's `CONTEXT_NODE` list and was six short of its 52: the borrow, mutate,
  yielding-borrow and yielding-mutate accessors, the isolated deallocator and the
  property-wrapped field init accessor. `$s4main1xSivy` read as `main.x.yielding_borrow`
  while `$s4main1xSivyTq`, the method descriptor for it, came back unread -- and the
  same for its property descriptor, dispatch thunk and coro function pointer, and for a
  Foundation symbol out of the real-world corpus's own shape. The set is the
  reference's now, pinned at 52, with a reference-verified vector for each of the six.
  Found by putting the names this library refuses to the reference.

- **MSVC: a parameter list that is nothing but the ellipsis is read.** `void f(...)` is
  C++, and clang writes it `?f@@YAXZZ` for this target -- the `Z` that marks a variadic
  list standing with no parameter in front of it; `??0P@ns@@QEAA@ZZ` is a constructor
  taking one and `?method@Variadic@hard@@QEBAHZZ` a method. All three were refused, and
  `tests/test_msvc.py` pinned the refusal as intended, on the belief that the marker
  needs a parameter to mark. Found by putting the names this library refuses to the
  reference -- the one direction the fuzzers cannot see -- and settled by compiling the
  four declarations: they are in `tools/corpus_sources/msvc/modern.cpp` now, and
  `msvc-clang.txt` is 160 of 160.

- **Itanium: an unexpanded pack expansion over a declarator type puts its ellipsis after
  the whole type, as the reference does.** `ParameterPackExpansion` prints its child --
  both halves of a declarator -- and then the dots, so llvm-cxxfilt spells `_Z1fDpFvvEv`
  as `f(void ()..., void)`. This put the dots in the left half alone, which is where a
  declarator's name goes: `f(void ...(), void)`, and `void (*...)()`, `int... [3]`,
  `void (A::*...)()` for a pointer to function, an array and a pointer to member --
  spellings neither reference prints. The GNU spelling brackets the type first and was
  already right; a type with no right half, `int*...`, is unchanged. Noticed while
  reviewing the `Dp` bracketing fix; no corpus vector carried the shape.

- **Pre-Itanium C++: a virtual table, thunk or `type_info` name whose body does not read
  is refused, not read as a function named after its tail.** `gnu_special` advances the
  cursor as it reads a virtual table's class, and on a class it could not read it
  returned with the cursor past it, so `demangle_prefix` read the rest of the name as a
  function: `_vt$t3Foo1Z_bar__Fi` came back `_bar(int)`. libiberty does the same --
  `_vt$t8BDDHookV1__pt__2_cFv` is `_c::_pt(void)` to it -- and a function named after
  the end of a virtual table's symbol is not a reading of that symbol. A `_vt`, `__vt_`,
  `__thunk_`, `__ti` or `__tf` prefix says what the name is, so a body that does not
  read as that refuses the name. Found by the new reference on its first run; the corpus
  is untouched.

- **Itanium: six gaps in expressions and special names, each settled against both
  references.** `co_await` (`aw`) had no branch at all and fell through to an
  unrecognised expression; it reads as a keyword unary operator, `co_await (1)` under
  the GNU spelling as c++filt prints it. `sizeof...` (`sZ`) tried only a template
  parameter, so the function-parameter form was refused; it takes both, and the
  parameter form comes out `sizeof... (fp)` as llvm-cxxfilt prints it -- c++filt prints
  `0` there, counting a pack a function parameter does not have, and is not followed.
  `GV`, `TH` and `TW` went through `encoding()`, which reads functions and nested special
  names too, so a guard variable was demangled for a function nobody declared
  (`_ZGVN1A1fEv`) and for another guard variable (`_ZGVGV1x`); they take the object name
  the ABI gives them, as `GR` always did, and both references refuse the same names.
  `GA` keeps `encoding()`, since GNU does read `_ZGATW1x`. `throw` bracketed its operand
  unconditionally under the GNU spelling; it follows the operand-kind rule every other
  operator does, so `throw {parm#1}` and `throw std::x` stay bare while `throw (1)` and
  `throw ({parm#1}())` keep their brackets. An unexpanded pack expansion -- `Dp` with no
  pack in scope, `sp` over one -- is bracketed the same way under GNU, `(int)...` and
  `(1)...` against a bare `A...` and `{parm#1}...`, with the LLVM spelling untouched. And
  `detect` claimed `_GLOBAL__` names that `parse` has never read, GNU's global
  constructors extension, and handed them back unchanged one step later; it no longer
  claims them. Issue #16.

- **Free Pascal, Delphi, JNI, pre-Itanium C++ and CodeWarrior: seven readings of names
  that are not declarations.** Free Pascal took a `$` with no parameter type behind it
  and a `$$` with no result -- `MYUNIT.ADD()` and `MYUNIT.ADD: ` -- and refuses both,
  except for the compiler's own `init`, `finalize`, `init_implicit` and
  `finalize_implicit` sections, which it does write with the lone separator (29 times
  in the real-world corpus). Delphi dropped a calling-convention letter it did not know
  and let `void` stand beside other parameters or under a reference (`foo(long double,
  )`, `foo(void&)`); an unknown letter is refused and `void` is a list only when it is
  the whole of it. JNI read `V` as a parameter type -- it is return-only, and the
  overload signature carries only parameters -- and took an overload head that unescapes
  to `a//b`, which the fallback path already refused. Pre-Itanium C++ read two argument
  lists off `foo__Fex`, as `foo(...)(long long)`: libiberty does the same, taking the
  `x` after the terminator for the start of another list, and a function returning a
  function is not a declaration, so this is refused -- a deliberate divergence from the
  reference, and one of very few. And CodeWarrior echoed a qualified name standing where
  the function's own name goes, so `Q23foo3bar__Fv` is `foo::bar()` rather than a
  function called `Q23foo3bar`, and nothing may follow its `...` either -- with
  pre-Itanium C++ refusing `foo__Fex`, this scheme had picked it up instead. Issue #13.

- **Swift: a number is read into the reference's own type, a resolver that answers itself
  is given up on, and a bad start is refused.** A run of digits went through `int()`,
  whose cap is 4,300 digits: past it a `ValueError` escaped `demangle_strict`, and short
  of it a run of eleven read as a number the reference never sees -- `demangleNatural`
  answers "no number" the moment the next digit would overflow an `int`, with that digit
  still unread, and no production takes a digit, so `$sS<eleven ones>i` is refused where
  this read it as `Swift.Int` with the digits taken for an absent repeat count. That rule
  is ported as written. The old mangling's number is 64 bits unsigned and the reference
  lets it wrap -- its own suite pins `_Ttu4222222222222222222222222_rW_2T_2TJ_` as the
  signature the low 64 bits count out -- so it wraps here too, which is also what keeps
  it printable, and a closure's number is printed through `(int)` as the reference prints
  it. A resolver whose fragment names another reference without end recursed until the
  interpreter gave up and `demangle_symbolic` let the `RecursionError` out; resolved
  fragments now stand at most 64 deep inside one another, and the entry point answers
  None past that as it does for any name it cannot read. And `end_of_name` with a
  negative start indexed from the end of the blob, or raised `IndexError`; it raises
  `ValueError` as `read` does. Issue #10.

- **Rust: seven places the legacy and v0 readers disagreed with rustc-demangle, read
  line by line against it.** A legacy path with no closing `E` read as a path (`_ZN3std`
  came back `std`) where the reference hands the name back unread. An escape the
  reference does not know refused the whole name where it prints the escape as it
  stands, so `_ZN11test$XX$fooE` is `test$XX$foo`. `$u..$` takes lowercase hex only, and
  a control character stays literal: `$u00AB$` and `$u0000$` print as written, `$u00ab$`
  is `«`. A surrogate is refused in both schemes -- `char::from_u32` refuses one where
  `chr` does not -- which also stops `demangleb` crashing with a `UnicodeEncodeError` on
  `_ZN14test$uD800$fooE` and on a punycode body spelling one. A bare trailing `h` is the
  hash marker with no digits, so `_ZN4test1hE` is `test`, and `test::h` when the hash is
  kept. The detector's hash test takes uppercase hex as the parser does, so
  `_ZN4test17h0123456789ABCDEFE` is read as Rust by both routes rather than handed to
  Itanium by one. And a bare `R` -- the leading underscore stripped by a symbol table, as
  a bare `ZN` already was -- is accepted when Rust is asked for by name, while
  auto-detection still needs `_R`. Every expectation is the reference's own answer.
  Issue #15.

- **MSVC: the ARM64EC marker is taken out of a name only once the name has failed to
  read with it, and four bounds reach where they did not.** `$$h` was stripped before
  the plain parse was tried, so `?foo$$hbar@@YAXXZ` -- a function named `foo$$hbar`,
  which `llvm-undname` reads as exactly that -- came back as `foobar`, and an MD5 name
  with the three characters inside its hash lost them. The plain reading is tried first
  and the marker rule is the fallback the comment always said it was; `tools/mutate.py`'s
  stand-in for the reference, which took the marker out unconditionally, now stands in
  only where the reference's own answer is not already ours. The `.` type-descriptor
  symbol path handed `parse_msvc_type` its limits and not its options, so `tag_kind`,
  `ms_keywords`, `leading_underscores` and `this_type` were inert on `.?AVFoo@@` while
  `demangle_type` honoured them on the same encoding. A nested symbol -- a template
  argument that is itself a decorated name -- and the probe that tells a data symbol
  from a scope were parsed with the default limits rather than the caller's, so a tight
  `max_depth` could be dodged by nesting the deep part. An MD5 name skipped the
  `max_output` check every other path went through. And an array's extents nested one
  `Array` node per extent with no depth check, so a count of 1000 was a `RecursionError`
  swallowed into a `ParseError` that called the name unreadable; it is a `LimitExceeded`
  naming the bound. Issue #11.

- **`demangle()`: a `Style` subclass was served the named entry, the first call lost its
  miss, and a bad argument failed late or with the wrong error.** The cache key held a
  style's *name*, and the check that kept a `Style` object out of the cache was
  `__class__ is Style`, so a subclass carrying a different builder under the name `llvm`
  was answered with whatever had been cached under `llvm` first; any `Style` instance
  now takes the uncached path. The very first call in a process looked the name up and
  *then* loaded the registry, whose loading clears the cache and its statistics, so
  `cache_stats()` reported no miss for it; the registry is now loaded before the cache is
  touched. `demangle_text`, `find_symbols` and `demangle_stream` only reached the check
  for an unknown language or style on the first word that happened to demangle, so plain
  prose passed a typo silently; they check up front, once per call rather than once per
  line. `Style.with_options` validated the language name in its mapping form and not in
  its object form, which added dead options under a name nothing reads; both forms now
  refuse an unknown language. And an unhashable `language`, `style` or `limits` -- a
  list, say -- surfaced as `TypeError: unhashable type` from inside the cache, and is
  reported as the unknown language, unknown style or unhashable limits it is. Reported
  from the failed lookup rather than checked for beforehand, because `Limits` is a frozen
  dataclass hashed from its fields on every call: pre-hashing it cost the warm path 713
  ns per call against 539 without, over two million cached lookups. The registry check
  and the style test that came with the fix are the registry's flag and a `__class__`
  test rather than two calls, for the same reason -- the warm path was 466 ns per call
  before the fix, 540 with it, and is 484 now, which `bench.py --check` had caught as a
  regression against its baseline. Issue #14.

- **Registry: a plugin refused for one alias no longer leaves its others behind.** An
  alias that would shadow a registered language name is refused, and every alias is
  checked before any is recorded, so a rejected plugin leaves the alias table exactly as
  it found it -- where the entry-point loader only warns and moves on, an alias pointing
  at a plugin that never arrived would have failed every later lookup by that name.

- **Nim, Go, Objective-C and D: four small refusals, each where the scheme said something
  other than no.** A Nim name holding a lone surrogate -- which is what `demangleb` hands
  the parser for a byte that is not UTF-8 -- escaped as a `UnicodeEncodeError` from the
  re-mangling check, out of `detect` and `demangle_strict` alike; it is refused now. A Go
  symbol with nothing after its package separator read as the empty string (`.` came back
  as `''`, `go:.` as `go:`), a dot dropped rather than a name read; an empty name, or an
  empty package on anything but a generated symbol, is refused. Objective-C's `parse` read
  `__block_literal_global` and `__block_descriptor` but the detector's screen never
  mentioned either, so auto-detection handed back unchanged what `language="objc"` read.
  And D's `detect` tested `str.isdigit`, which is Unicode-aware, where the parser takes
  only `0`-`9`, so `_D²foo` was claimed and then refused. Issue #12.

### Conformance

- **A fourth MSVC name where the reference is wrong, established rather than assumed.**
  A deduced return type is written `?` and a name -- `?A?<auto>@@` -- and takes a
  qualifier like any other type, so `const auto structured_const()` is `?B?<auto>@@`.
  `CustomTypeNode::outputPre` in LLVM's `MSNodes.cpp` is `Identifier->output(OB, Flags);`
  and nothing else, where every other type node's writes its qualifiers first, so
  llvm-undname 18.1.3 prints `<auto> __cdecl hard::structured_const(void)` -- the
  declaration of a different function. Not a refusal but a wrong reading, which is the
  worse kind.

  Compiler-emitted, so it is settled from the source rather than argued about: the
  `const auto` function is in `tools/corpus_sources/msvc/modern.cpp` next to the `auto`
  one whose unqualified `?A?<auto>@@` the reference does read, the expected column in
  `tests/conformance/msvc-reference-defects.txt` is the declaration, and
  `tools/generate_corpus.py` excludes it so a regeneration cannot record the wrong answer
  -- verified by regenerating `msvc-clang.txt` byte for byte. An `ACCEPTED` rule in
  `tools/enumerate.py` carries the same reason for the fuzzers, which reached this shape
  by mutation: `tools/mutate.py --scheme msvc --seed 101 --count 150000` now reports
  nothing, as `--seed 202` does.

### Fixed

- **MSVC: a name that opens with `?` where no code claims it is an identifier, not a
  refusal and not an operator.** The reference reads three name positions with three
  functions -- `demangleUnqualifiedSymbolName`, `demangleUnqualifiedTypeName` and
  `demangleNameScopePiece` -- and each claims a different set of codes: a template
  anywhere, an operator only where a symbol names itself, a namespace or a scope number
  only where a scope is being named. What no code claims falls through to the same
  `demangleSimpleName` a plain name uses, `?` and all, recorded for back-references like
  any other. This parser reads all three positions with one function and allowed an
  operator in every leading one.

  Mostly that showed as a refusal, but through a pointer to member it produced a
  declaration: a class named `?DecoderStream` came back as
  `media::$01::ecoderStream::operator*::*`, which is the plausible lie this library
  exists not to tell. Found by `tools/mutate.py --scheme msvc --seed 202`, which now
  reports nothing at 150,000 mutants. Over a 2,934-name probe of every `?` shape in every
  name position, divergence from llvm-undname 18.1.3 went from 177 to 0 -- with no case
  in either direction where one reads and the other refuses.

  Two rules moved with it. A scope number is now recognised by the reference's own
  lookahead (`startsWithLocalScopePattern`) rather than by trying to read one, so `?0B@`
  -- a digit with no symbol after it -- is the name `?0B` instead of a refusal; deciding
  by lookahead matters because reading and falling back would have already spent a nested
  symbol's worth of entries on the shared back-reference table. And an anonymous
  namespace's discriminator is now whatever stands before the `@` rather than only `0x`
  and hex digits: it is never printed, only recorded, so checking its spelling refused
  names for no gain.

- **MSVC: a bare type encoding made an allowance only a symbol is entitled to.**
  `parse_msvc_type` -- what `demangle --types -l msvc` and `parse_type` reach -- left the
  "this is the symbol's own name" flag set, so the class a type names could be read as an
  operator and, worse, a template standing as that type was not recorded for
  back-references. `P6AXV?$A@H@@V0@@Z` was refused on its own and read inside
  `??_R0P6AXV?$A@H@@V0@@Z@8`, which is the same type either way.

### Performance

- **Rust's tree path: 12% off, by giving it the scope object the text path already had.**
  `Printer.node` brackets every grammar production, and under a tree sink it returned a
  `@contextlib.contextmanager` generator -- a generator, a `_GeneratorContextManager`
  around it and two `next` calls, five frames to reach one `open` and one `close`, 89,796
  times over the Rust corpora. `_NoScope`, the hand-written no-op the *text* path returns,
  exists for precisely this reason and says so in its comment: it was 8% there. The tree
  path never got the same treatment. `_Scope` is that class with the two methods filled
  in.

  637.9ms to 561.4ms over the 5,752 corpus names the scheme reads, measured by alternating
  the two versions three times at medians of seven, with no overlap between the sets;
  `parse()` against `demangle_strict()` goes from 1.61x to 1.35x. Every tree still spells
  exactly what the text path spells -- 17,256 readings across three styles, zero
  divergences -- which is the invariant the whole design rests on.

  Stopped there deliberately. What remains is `_Rust.__init__` summing its parts to set
  `size`, and `size` is what `_check_length` enforces `max_output` against. The sink knows
  that figure in O(1) and could hand it over, but a wrong `size` is a bound on untrusted
  input that silently does not hold, and a few percent does not buy that risk.

### Added

- **The last three option knobs on the roadmap's list, and the reference to check two of
  them against.** `--strip-underscore` is `c++filt`'s and `llvm-cxxfilt`'s, which agree
  on every case: one underscore, and a name that does not read once stripped comes back
  as it arrived rather than a character short. `--ret-postfix` is libiberty's
  `DMGL_RET_POSTFIX`, the return type after the parameter list with no space between
  them. `--keep-hash` is rustc-demangle's `{}` in place of its `{:#}`.

  No shipped tool exposes `DMGL_RET_POSTFIX`, so rather than implement it from the
  source's semantics alone, libiberty's `cp-demangle.c` was built at the gcc-13 tag
  behind a twenty-line `main` -- the same thing this repository already does for Swift
  and Rust -- and both return-type flags scored against it: 342 of the 345 corpus names
  it reads, with the three left over differing in a `std::` abbreviation under either
  flag alike. `tools/rustc-demangle-reference` grew a `--keep-hash` of its own so the
  Rust knob has an oracle too: **5,751 of 5,753**.

  `--keep-hash` is one option and not two because that is how the reference has it. The
  same `alternate` bit hides the legacy `17h<16 hex>` component, the v0 crate
  disambiguator *and* the type suffix on an integer const, so `{}` writes
  `features[9f05e0465351d495]::const_signed::<-17i32>` where `{:#}` writes
  `features::const_signed::<-17>`. `RustOptions` carries it.

- **The documentation is now checked against the code, not just the README.** The
  README's counts, version and printed output have been verified by
  `tests/test_readme.py` for a while; nothing covered the rest of `docs/`. Two rules
  now do, and both were written because what they check had already drifted: every name
  in `demangle.__all__` must be rendered somewhere in the API reference, and every
  registered scheme must have a section. `tests/test_docs.py` also runs the examples on
  `docs/reference/api.md`, which print a call and its result the way the README's do.

- **A cross-scheme contract, stated and enforced.** `tests/test_parity.py` holds all
  fourteen schemes to the same behaviour where behaviour can be the same -- which is not
  output, since the schemes decode different grammars, but the contract around it:
  `demangle()` never raises and returns an unread name unchanged, `demangle_strict()`
  refuses with a `DemanglingError` and nothing else, `parse()` and `demangle_strict()`
  agree about what is readable, the bytes entry points answer what the text ones answer,
  and every scheme accepts every style. The bytes-against-text check runs over all
  77,754 distinct names in every corpus.

  It records one intentional divergence, with its reason. For every scheme but Ada, an
  answer equal to the input means the name was refused; a GNAT symbol is a lower-case
  dotted path with no marker, so a bare identifier is a valid Ada unit name that spells
  itself -- which is what libiberty's `ada_demangle` does too. `detect()` still declines
  it, so autodetection never claims one. A test asserts that this remains the *only*
  such case, so the exception list cannot quietly grow.

- **A Swift reference demangler, built from source.** Nothing a distribution ships reads
  a Swift name -- `llvm-cxxfilt` and `c++filt` both decline a `$s` outright -- so until
  now the largest scheme in this repository had no oracle: 8,494 real-world names, 514
  compiler vectors and 217 simplified ones, all resting on expectations recorded once
  with no way to re-derive them and no way to put a *new* name to a reference.
  `tools/swift-demangle-reference/` builds swiftlang/swift's own `lib/Demangling` --
  eleven files, unmodified, at a pinned revision -- behind the same line-per-name front
  end the Rust reference uses. It needs a C++17 compiler, LLVM's headers and one fetch
  from github.com: no Swift toolchain, no CMake, no LLVM libraries.

  The revision is a commit on `main` and not a release tag, and that was measured rather
  than assumed. Every shipped release refuses part of the compiler's own vector file:
  `manglings.txt` holds 446 rows at 5.10.1, 500 at 6.3.3 and 514 on `main`, and 5.10.1
  scores 455 of the 514. It also settles a claim this repository had been making: the
  corpora were credited to `swift-demangle` 5.10.1, and 5.10.1 is not what recorded
  them -- it spells `$s4main3fooyySiFyyXEfU_TA.1` the other way round, exactly as its own
  `manglings.txt` at that tag expects. `tools/swift-demangle-reference/README.md` carries
  the measurements.

  Swift is now a job in `tools/enumerate.py` and a scheme in `tools/mutate.py`, and CI
  builds the reference before both. Three defects came out of the first sweeps; all are
  below.

- **The five spellings that stood between the `gnu` style and `c++filt`.** Over the
  217,730 distinct Itanium symbols in every shared library a stock Ubuntu 24.04 ships,
  the gnu style differed from `c++filt` 2.42 on 80 of the 217,057 it reads. It differs
  on 3, and all three are the `std::once_flag::_Prepare_execution` shape where
  libstdc++'s own header settles it against GNU -- so what is left is a shortfall of the
  reference. In `libLLVM.so.18.1` alone it now reads all 44,093 names `c++filt` reads
  and spells every one of them byte for byte as it does.

  Each was read off `c++filt` with probes rather than guessed, and each is an option
  that is off under `llvm`:

  - `&entity` in a template argument, 60 names, all of them LLVM's `sandboxir`. GNU
    prints `&A::f` where llvm-cxxfilt prints the whole declaration `&A::f(int)`, and
    brackets it -- `&(A::f() const)`, `&(void A::f<int>())`, `&(f())` -- for every shape
    that is not a bare *qualified* function name.
  - Operand bracketing, 11 names and every expression the corpus does not cover. GNU
    brackets by *kind* rather than by precedence: a name, a qualified name, a braced
    initialiser list and a function parameter go bare and everything else is wrapped, so
    it writes `(1)+(2)` and `!(x<int>)` but `std::x+(2)` and `{parm#1}+(2)`. Arguments
    on a *qualifier* do not make a name a template-id -- `!is_array<T>::value` is
    unbracketed -- so the last component decides. Also `sizeof {parm#1}` against
    `sizeof (1)`, `noexcept({parm#1})`, and `(1)?(2) : (3)`.
  - A doubled cv-qualifier, 3 names. `const` applied to a type that already carries it
    adds nothing, so `c++filt` folds the repeat and `llvm-cxxfilt` keeps it; the outer
    one wins, which is why `K V K i` and `K K V i` both print `volatile const`. Verified
    over all 39 sequences of one to three qualifiers, and its boundaries: an array
    passes qualifiers through to its elements, every other declarator stops them.
  - The `{default arg#1}` scope of an entity declared in a default argument, 2 names,
    which llvm-cxxfilt drops -- giving one name to two different lambdas when a function
    has one in its body too.
  - A generic lambda's `auto:1`. `[](auto a, auto b)` is mangled as references to
    parameters the closure never declared, and GNU numbers them by *index*, so
    `Ul T0_ T_ E` is `{lambda(auto:2, auto:1)#1}`. The number is the only thing that
    tells two of them apart. This closes the last open item under ROADMAP heading 0 for
    that style.


- **The five `<special-name>` productions GNU reads and LLVM does not**, and GNU's
  wording for the two both read but word differently. `TF <type>` (`typeinfo fn for`),
  `TJ <type>` (`java Class for`) and `GA <encoding>` (`hidden alias for`) are GNU
  extensions rather than ABI productions -- libiberty's `d_special_name` reads them,
  llvm-cxxfilt refuses them, and this refused them too. `GTt` and `GTn`, the transaction
  clones, were already read. In the `gnu` style `TH` and `TW` are now `TLS init function
  for x` and `TLS wrapper function for x`, which is what `c++filt` prints; the default
  `llvm` style keeps `thread-local initialization routine for x`. The whole table is
  pinned against both references, in both styles, by `tests/test_special_names.py`.

  Honest about the size of it: `TF`, `TJ` and `GA` appear in none of the 345,601 symbols
  in the shared libraries this was measured against -- `TJ` is gcj's, which no longer
  ships. `TH` does appear, and was worded wrongly under `gnu`.

- **Ada, as GNAT encodes it.** The last of the pre-Itanium formats libiberty still
  carries: when the GNU v2, lucid, ARM and HP styles were dropped from the default,
  `--format=gnat` stayed. The reference is `ada_demangle` in `libiberty/cplus-dem.c`,
  with GCC's own `exp_dbug.ads` documenting the encoding normatively. Narrow but
  concentrated -- avionics, rail, defence.

  **34 of 34** against the cases `demangle-expected` marks `--format=gnat`. One of them
  is a name the reference declines, printing `<x_E>`; that is recorded as the name
  unchanged, which is how `demangle()` says the same thing.

  There are no types in it -- an Ada symbol names an entity and stops -- so the grammar
  is small and the detection is the whole problem. `yz__qrs` is a package and a
  subprogram, and it is equally what any C program writes. Parsing the name and claiming
  whatever parses reads 797 names from the other corpora here and **6,764 real symbols**
  from this machine's own libraries as Ada, which is not detection but a coin toss with
  a confident voice.

  So a name is claimed only when it carries something GNAT wrote and a C compiler would
  not -- `_ada_`, an `O`-operator, a `TK` task suffix, a `P`/`N` protected subprogram, a
  stream `S[RWIO]`, a controlled `D[FA]`, an `X` body-nested marker, a `___elabb`-style
  special name, a `_B`/`_E` entry body, an overload number -- *and* the whole name is
  accounted for. That second half exists because several of the reference's suffixes stop
  reading and abandon the rest: `rDF16_`, the Itanium encoding of `_Float16 restrict`,
  really does parse as `r.Finalize` with `16_` to spare. Measured under the whole rule:
  **0** claims over the other schemes' 81,457 names and **0** over 339,117 real symbols.

  The cost is that 4 of the 34 vectors are not auto-detected, being lower-case
  identifiers joined by `__` and nothing else. They read under `language="ada"`. Not
  claiming a name returns it unchanged, which is what an unreadable name does anyway;
  claiming someone else's rewrites it into a plausible lie.
- **MSVC: the `UnDecorateSymbolName` mask bits `llvm-undname` has no flag for.** Four new
  `MsvcOptions` fields -- `ms_keywords`, `leading_underscores`, `this_type` and `tag_kind`
  -- with `--no-ms-keywords`, `--no-leading-underscores`, `--no-this-type` and
  `--no-tag-kind` beside them on the command line. `tag_kind` is the one an analyst
  reaches for: MSVC mangles an elaborated type specifier onto every user-defined type, so
  a signature reads `struct S const *` where the source said `S const *`.

  **1064 of 1064** against Microsoft's own `dbghelp.dll` 10.0.26100.8328, driven over the
  same 609 names as the corpus next door by `tools/generate_msvc_dbghelp_corpus.py`. That
  reference runs on Windows and nothing else, which is why these had been left out; the
  corpus it writes is checked in, so the test suite still needs neither Windows nor a
  reference binary.

  The two references do not spell a name alike, so `dbghelp`'s answer could not simply be
  copied down: it prints `__ptr64`, writes `char * const` and `int (__cdecl*)(void)`, and
  puts no space after a comma. Its answer goes through eight spacing rewrites first, and
  each one is *proved* on every name it is used for -- a name is in the corpus only if
  rewriting the reference's unflagged answer reproduces the spelling
  `msvc-llvm-corpus.txt` already pins against `llvm-undname`. 478 of the 609 qualified.
  The reference declines four; the other 127 are names where the two disagree about
  spelling rather than about spacing -- `char *const __restrict` against
  `char *__restrict const` -- and reconciling those would mean inventing a spelling.

  These four do not reach the way the five next door reach, and that is the reference's
  doing rather than a convenience. `llvm-undname`'s flags are declaration-level and stop
  at the edge of the symbol; Microsoft's are lexical and reach every occurrence of what
  they name -- inside a template argument, inside a parameter of function-pointer type,
  and inside the enclosing symbol a local name is scoped by. So `--no-calling-convention`
  over `int (__cdecl * __cdecl fn(void))(int)` drops one of the two conventions and
  `--no-ms-keywords` drops both.

  The rest of the mask has no field, and `tests/test_msvc_options.py` says why for each
  rather than leaving the omission unexplained. Nine bits change no spelling at all over
  the corpus, including `UNDNAME_NO_PTR64` and `UNDNAME_32_BIT_DECODE`, and
  `UNDNAME_NO_MS_THISTYPE` and `UNDNAME_NO_CV_THISTYPE`, which this `dbghelp` honours only
  as the pair `UNDNAME_NO_THISTYPE`. `UNDNAME_NO_ARGUMENTS` is worse than inert: it
  refuses 600 of the 605 names it is given and answers the other five with text that is
  not a declaration of anything. And `UNDNAME_NAME_ONLY` -- which the issue asking for
  these flags took to be `signature().qualified_name` already -- is a whole reduced
  spelling rather than a suppression that composes: it discards a vftable's base path,
  answering three different vtables with `B::A::`vftable'`, which is the same loss
  `UNDNAME_DIVERGENCES` records `llvm-undname` making and is refused here for the same
  reason. Measured rather than asserted: the two agree on 423 of 478 names, and
  `tests/conformance/msvc-name-only.txt` holds the reference's answers.

- **Metrowerks CodeWarrior C++.** The other pre-Itanium mangling, and the one libiberty
  never read: `cplus-dem.c` has no CodeWarrior flag, `demangle-expected` has no vectors
  for it, and binutils has never demangled one. GameCube and Wii titles, Palm OS, BeOS
  and classic Mac OS were built with it, which is why the reference is a decompilation
  project's tool -- `encounter/cwdemangle`, public domain under CC0-1.0 -- rather than a
  compiler vendor's.

  **47 of 47** against that tool's own test module, under all three of its option
  settings.

  It looks like the ARM encoding and is not. A template argument list is written out
  *literally* in the symbol, `single_ptr<10CModelData>`, so finding where the name ends
  means counting brackets before looking for the `__`. A pointer-to-member is
  `M<class>F` followed by two hidden parameters whose spelling says whether the member
  function is `const`. A function-local static is `@LOCAL@f@v` on Wii and
  `v$localstatic1$f` on GameCube. And the type spelling is the reference's own:
  `const char*`, not `char const *`.

  The two pre-Itanium schemes overlap, and the split between them is a decision rather
  than a fallout. `AtEnd__13ivRubberGroup` is valid under both, both readings parse, and
  they differ only in spelling -- so GNU v2 is offered first and the commoner mangling
  wins the tie. What is unambiguously CodeWarrior, GNU v2 now refuses rather than
  mis-reads: a literal `<...>` argument list (no GNU v2 compiler writes one), a `__ct`
  or `__dt` marker the `gnu` style does not know and would spell as an ordinary function
  name, and a declarator with an empty pointer slot -- `int (CGuiWidget::)(...)` -- which
  is what GNU v2's reading of a CodeWarrior pointer-to-member produces and is not
  something C++ spells. `@LOCAL@` and `@GUARD@` are left by the Delphi scheme, which
  otherwise claims every leading `@`.

  Detection is held to the same bar: **0** claims over the 80,748 names in the other
  schemes' corpora, and **0** over 339,117 symbols from real shared libraries.

- **Pre-Itanium C++: g++ 2.x, cfront/ARM, Lucid, HP aCC and EDG.** Everything C++ before
  the Itanium ABI, which is what a binary from before 2000 -- and anything HP's or
  Lucid's compilers built after it -- holds. Five manglings, and one demangler, because
  that is how libiberty implements them: `cplus-dem.c` reads all five under five style
  flags, and this is a transcription of it at GCC 8.3.0, the last release that carried
  it before GCC 9 deleted it.

  **1324 of 1324** against that same tree's own `demangle-expected`: every case it marks
  `--format=gnu`, `--format=lucid`, `--format=arm` or `--format=hp` -- 662 names -- scored
  under both settings of `DMGL_PARAMS`, because the file records both spellings and they
  reach the parser differently.

  The style is an option rather than something detection works out, and deliberately:
  `__ct__1cFi` is `c::c(int)` to a cfront compiler and `c::__ct(int)` to g++, both
  readings parse, and nothing in the name says which is right. `gnu` is the default;
  `demangle.style("llvm", gnuv2={"style": "arm"})` picks another, and `params` and `ansi`
  are there beside it as the reference's other two flags.

  Detection is the whole risk. A name in this family is an ordinary C identifier with a
  `__` somewhere in it -- `AtEnd__13ivRubberGroup` is something a C compiler would have
  accepted -- so there is no prefix to key on, and a scheme that guessed would rewrite
  other people's symbols into plausible lies. Three things instead: the scheme is offered
  *last*, after Itanium, so it only sees what nothing else claimed; `detect` runs the
  whole parse rather than a shape test; and a reading has to have decoded something a C++
  name has -- a name whose components are not identifiers, a `static` with no class to be
  static in, a label with nothing keyed to it, a parameter with no type in it -- or it is
  refused. Measured, not argued: over the 80,748 names in every other scheme's corpus it
  claims **none**, and over **339,117** symbols from this machine's own shared libraries
  it claims **one** -- `drm_intel_gem_bo_map__wc`, where `wc` is a valid argument list and
  `c++filt --format=gnu` reads it identically.

  Two places are stricter than the reference, both where the reference reads something
  that is not a type: a class name of length zero, and a type that spells no base type at
  all. Neither appears in its own vectors, and the second is what
  `drm_intel_gem_bo_map__cpu` looked like.

- **ARM64EC hybrid names.** A function built for the hybrid ABI carries `$$h` after its
  qualified name, and this refused every one of them. So does everything else:
  `llvm-undname` 18.1.3 refuses `?func@@$$hYAXXZ`, and current upstream has no `$$h` in
  `MicrosoftDemangle.cpp` -- there is no reference *spelling* to copy, and inventing one
  is how a demangler starts inventing.

  There is a normative *rule*, though. LLVM's `getArm64ECDemangledFunctionName` says what
  an ARM64EC name is the hybrid form of, and it is what the compiler emits an `EXPORTAS`
  directive against -- so its answer is the name the linker resolves. An MD5 name loses a
  trailing `$$h@`; any other loses the first `$$h` wherever it stands. This reads the name
  that leaves, as a *fallback*, so a name that already parses is never rewritten.

  That makes the conformance check exact without a reference binary: **606 of 606** names
  from LLVM's own corpus, with the marker inserted where LLVM's *mangler* puts it,
  demangling to what the name without it demangles to. The `#name` form is recognised and
  deliberately not read -- it would mean claiming every string opening with a `#` to strip
  one character.

- **MSVC RTTI type descriptor names, `.PEAX` and `.?AVFoo@@`.** A `type_info` points at
  a string and the linker spells it as a `.` followed by a bare type encoding. It is not
  a decorated name -- no `?`, nothing declared -- so every one was refused, and a PE
  symbol dump full of them said nothing. **106 of 106** against `llvm-undname`, counting
  the descriptor *objects* (`??_R0<type>@8`) beside the names.

  Claiming a leading `.` where a symbol table is full of `.text`, `.L1234` and
  `.constprop.0` is the risk, and the answer is measurement rather than argument: what
  follows the dot has to parse as a *whole* type before anything is said about it, and
  none of the 731 dot-prefixed names in the checked-in corpora, nor any of 51 section and
  label names, is claimed. The Objective-C scheme still wins `._OBJC_CLASS_...`, which is
  what priority is for.

- **The marker in an RTTI descriptor goes where a declarator goes.** `??_R0PEAY01H@8` was
  `int (*)[2] \`RTTI Type Descriptor'` and the reference prints
  `int (*\`RTTI Type Descriptor')[2]`: it is spelled as the name being declared, not
  appended after the type. Only visible on a type that wraps its name, which is why the
  one such vector in the corpus did not catch it.

- **The stream filter and the tree, as library API rather than as CLI internals.** Three
  shapes a Python caller expects and did not find, each of which already had a working
  implementation inside the command or behind a private helper.

  `demangle_text()` and `demangle_stream()` substitute every symbol-shaped word in mixed
  text and copy the rest through -- what `nm ... | demangle` does, without shelling out
  to our own command. rustc-demangle ships `demangle_stream` as a crate function rather
  than only inside `rustfilt`; the precedent is clear. `find_symbols()` is the same scan
  without the substitution, giving the *span* of each symbol -- the question
  `microsoftDemangle`'s `n_read` out-parameter and `llvm-undname --warn-trailing` answer
  in C, here for every scheme at once. The command and the library share one tokenizer,
  because two would drift and the drift would be silent.

  `Node.to_dict()` turns a tree into plain data, `demangle --json` prints it, and every
  node carries `__match_args__`, so `match Pointer(Builtin(name))` works -- which is what
  "returns a walkable tree" means to a Python caller now. `node_kinds()` publishes the
  vocabulary to switch on, per scheme or as a whole: `swift-demangle` prints `kind=`
  dumps and libiberty publishes a hundred `DEMANGLE_COMPONENT_*` enumerators for the same
  reason, and a test checks the list against every corpus so it cannot drift.

  A node reached more than once is written out once, with an `id`, and afterwards as
  `{"$ref": id}`. That is not a size optimisation: the structure is a *graph*. Itanium's
  substitutions make one component reachable from several places, and a Rust node names
  its children twice over -- `parts` orders them, `base` and `arguments` say what they
  are -- so writing every occurrence in full doubles per level. One real symbol from the
  Rust toolchain cost 4.7 seconds and 363MB that way before this; it is under a second
  and 32MB now, and bounded by the graph rather than by its expansion.

- **Swift's simplified spelling, exact against the compiler's own 217 vectors.** What
  `swift-demangle --simplified` prints, and what Xcode and LLDB show in a stack trace:
  `Either` for `Monads.Either`, `(_:)` for `(Swift.Int) -> Swift.UInt`,
  `specialized f()` for a page of specialisation arguments, `destroy for T` for
  `destroy value witness for T`.

  Built as options the printer consults rather than as a pass over the text, which is
  where the reference builds it and for the reason it has to be: dropping a module
  qualification means knowing which run of characters *was* the module, and after
  printing nothing does. `SwiftOptions` carries the twelve flags upstream's
  `SimplifiedUIDemangleOptions()` bundle actually changes here -- the rest of its
  fourteen either match this printer already or change nothing over the 217 vectors, and
  a flag no vector exercises is a flag with no reference behind it.

  `demangle --simplified` on the command line, `style("llvm", swift=SIMPLIFIED_OPTIONS)`
  from the library. Scored **217 of 217** and pinned, corpus checked in.

- **A per-call options object: `style()`, and MSVC's five suppression flags.** The two
  named styles say how to *spell* a name; what a caller usually wants to vary is how much
  of it to spell, and every peer tool composes that at the call site --
  `llvm-undname --no-calling-convention`, `UnDecorateSymbolName`'s mask, `c++filt -p`.
  Doing it here meant building a `Style` and registering it globally, which is a process-
  wide change for one question.

      demangle(name, style=demangle.style("llvm", msvc={"calling_convention": False}))

  `Style.with_options` is the composition and `style()` the front door. A composed style
  is an object rather than a registered name, and `demangle()` deliberately does not cache
  a call that passes one, so one caller's narrower spelling is never served to another.

  The MSVC scheme grew the five options `llvm-undname` has, spelled and meaning the same:
  `calling_convention`, `access_specifier`, `member_type`, `return_type`, `variable_type`,
  with `--no-...` flags on the command line. `--no-return-type` now goes through the
  option for MSVC rather than through the render-time cut, and that is a fix: a return
  type there wraps *around* the declarator, so `?fn@@YAP6AHH@ZXZ` had no prefix to strip
  and came back unchanged.

  Scored at **1,250 of 1,253** against `llvm-undname` over the differences the flags make
  on LLVM's own 609-name corpus, pinned in `tests/conformance/msvc-suppressions.txt`. The
  three are names where the reference's own `--no-return-type` leaves an unclosed
  bracket. Three rules were derived from the reference rather than guessed, and each
  reads as a bug until you watch it happen: a function reached as a *pointer's* pointee
  keeps its calling convention, because the pointer prints it rather than the signature;
  a symbol naming a *scope* keeps its full spelling; and `extern "C" ` groups with
  `static` and `virtual` rather than with the access specifier.

- **Bare type encodings: `demangle_type()`, `parse_type()`, and `demangle --types`.**
  A `typeinfo` name, an MSVC RTTI type descriptor and a Swift metadata typeref carry a
  *type* rather than a symbol, and nothing in this package could read one. Itanium, MSVC
  and Swift now each expose a `parse_type` on their plugin, and the two public entry
  points dispatch to it; the schemes with no type grammar of their own say so by name in
  the error rather than failing obscurely.

  `language` is required, and is the whole design of the interface. A symbol announces
  its scheme -- `_Z`, `?`, `$s` -- and a type encoding announces nothing at all: `Si` is
  `std::istream` read as Itanium and `Swift.Int` read as Swift, and no evidence in the
  string decides between them. Detection is not merely unimplemented here, it is
  impossible, which is why every reference puts this behind a flag of its own --
  `c++filt -t`, libiberty's `DMGL_TYPES`, `UnDecorateSymbolName`'s `UNDNAME_TYPE_ONLY`.
  On the command line `--types` reads one encoding per argument or per line rather than
  filtering symbols out of mixed text, because a type encoding is an ordinary word and
  `I like Pi` must not become `I like int*`.

  `demangleb_type()` and `parseb_type()` go with them, because a type encoding is read
  out of a binary as often as a symbol is -- an Itanium `typeinfo` name sits in
  `.rodata` and an MSVC type descriptor's name in `.rdata`.

  Scored over 1,076 encodings against **both** references, one corpus each because the
  two spell the same types differently: **1,076 of 1,076** against `llvm-cxxfilt
  --types` (18.1.3) and **1,073 of 1,076** against `c++filt -t` (binutils 2.42), pinned
  in both directions. The three misses are a doubled `KK` cv-qualifier, which GNU folds
  away and LLVM keeps; no compiler emits one, since the ABI writes a single
  `<CV-qualifiers>` group per type.

- **Itanium `tr` and `tw`, the throw expressions.** `decltype(throw)` and
  `decltype(throw 1)` were refused outright. Both references read them and spell the
  operand differently -- GNU brackets it, LLVM writes it after a space -- so the
  existing `gnu_expression_spelling` option carries the difference.

- **Swift symbolic references**, and an API that takes the binary too. A mangled name in
  Swift *metadata* is not always self-contained: where it would have to spell a type the
  image already describes, the compiler writes a one-byte marker and a four-byte signed
  offset relative to itself. The bytes are transcribed from
  `Demangler.cpp::demangleSymbolicReference` -- `01` and `02` for a context descriptor
  direct and indirect, `09` for an accessor function, `0A` and `0B` for the two extended
  existential shapes, `03`-`08` and `0C` reserved and refused, `FF` alignment padding and
  skipped.

  Two consequences fall out of that encoding, and both are handled here. A metadata blob
  **cannot be split on NUL**, because the four offset bytes are arbitrary and very often
  hold a zero -- `symbolic.end_of_name` walks a name instead, which is what Swift's own
  reflection reader does. And a name holding one **is not text**, so
  `swift.demangle_symbolic` takes `bytes` where the rest of the package takes `str`.

  Resolving one needs the image, so `resolve.ContextResolver` reads the descriptor the
  offset reaches, walks its `Parent` chain to the module, and hands back a *mangled
  fragment* -- `4demo5PointV` -- which the demangler then reads in place. A fragment
  rather than a finished spelling is what keeps the rest of the mangling working: a
  reference may be the base of a bound generic, and "types register as substitutions even
  when symbolically referenced", so a later `AA` refers back to it. `Image`, `elf_image`
  and `macho_image` map a file into addresses; a caller with a debugger or a memory dump
  supplies its own `read`.

  Verified twice over, and neither check is this library's own opinion. **Resolution**:
  every symbolic reference in the Swift 5.10.1 runtime that lands on a descriptor the
  linker named -- 4,528 of them -- resolves to the name that symbol demangles to, with
  `swift-demangle` reading both sides. **Spelling**: each reference replaced by the
  fragment it resolved to gives a self-contained name, and `swift-demangle` agrees with
  what we spelled on 4,799 of 4,799. A further 856 are set aside because splicing itself
  changes their meaning: a symbolic reference contributes one substitution and its
  spelled-out equivalent contributes one per nominal component, which shifts every later
  back-reference.

  Getting the last 35 right meant reading a descriptor's **import info**, the components
  after the name that a Clang-imported type carries: `N` gives the ABI name and `S` the
  symbol namespace, whose value `t` means the descriptor came from a C `typedef` and is
  written as a type alias. Without it `__C.CFArrayRef` reads as `__C.CFArray`, which is
  the user-facing name and not the one the compiler mangles.

- **Objective-C symbol names**, across all three runtimes. Objective-C is barely
  mangled, and what mangling there is belongs to the compiler rather than the language,
  so the rules are transcribed from clang's `lib/AST/Mangle.cpp`,
  `lib/CodeGen/CGObjCMac.cpp` and `lib/CodeGen/CGObjCGNU.cpp`, and from the symbols GCC's
  own front end left in the shipped `libobjc.a`. Four families are read: the Apple
  runtimes' `-[NSString stringWithFormat:]`, the GNU family's `_i_NSString__length`,
  Apple's `_OBJC_CLASS_$_NSString` data symbols and the fragile ABI's
  `.objc_class_name_NSString`, plus block invocation functions, whose parent method is
  length-prefixed by `mangleObjCMethodNameAsSourceName`, and the GNU runtime's type
  encodings, where `@` is written as a control byte because `@` marks a version in an
  ELF symbol.

  There is no reference demangler, so the expected output is not this library's own:
  every corpus symbol was emitted by clang 18.1.3 for Objective-C this package wrote,
  and the expectation is what the *declaration* said. 2,665 of 2,665 across the macOS,
  i386-fragile and GNUstep 2.0 ABIs, and every readable symbol in the shipped
  `libobjc.a`.

  **The GNU-family method mangling is not injective**, and clang says so where it writes
  it: "it has obvious collisions in the face of underscores within class names, category
  names, and selectors". A `:` and a field separator are both `_`. Every reading that
  re-mangles to the symbol is found; the preferred one is the reading that needs no
  category, because a method outside a category leaves that field empty and its two
  separators fall together into a visible doubled underscore. Measured: 445 of 445 when
  the identifiers are written the way Objective-C is written, 396 of 422 on a corpus
  built to put underscores in all three, and `ambiguous` is set on every name where
  another reading exists. The 26 are listed by name in
  `tests/conformance/objc-lossy.txt`.

  Two GNUstep forms are refused rather than guessed at. `.objc_category_FooBar` joins the
  two names with no separator at all -- `CGObjCGNU.cpp` writes
  `".objc_category_" + ClassName + CategoryName` -- so nothing can say where one ends.

  The `_i_`/`_c_` method form is shaped like an ordinary C identifier, so whether to
  claim it on sight had to be measured rather than argued: over 375,190 symbols from 400
  shared libraries and archives, plus this package's corpora and the shipped libstdc++,
  libLLVM, libclang-cpp and Swift runtime, it claims exactly five names, and all five
  are real Objective-C methods in `libobjc.a`.

- **Swift symbol names**, both manglings. A port of the compiler's own demangler and node
  printer, because nothing smaller is enough: the mangling is postfix and compresses
  against three tables that span a whole name, so a symbol cannot be read a piece at a
  time, and how a piece is *spelled* depends on where it sits in the tree. Exact against
  `swift-demangle` 5.10.1 over all 48,368 `$s` symbols in the shipped runtime and
  Foundation, and over all 376 cases in the compiler's own
  `test/Demangle/Inputs/manglings.txt` -- which covers SIL function types,
  function-signature specialisations, key-path thunks, autodiff, macro expansions and
  the Swift 3 mangling, still what the ObjC runtime holds for a Swift class. It refuses
  exactly the 69 names the reference itself refuses.

- **Nim symbol names.** Nim compiles to C, so a Nim symbol is an ordinary C identifier
  with no prefix to key on, and nothing in the toolchain reads one back. The rules are
  transcribed from the compiler's `mangleutils.mangle` and
  `modulegraphs.uniqueModuleName`; the correctness argument is Go's -- re-mangling what
  is read must reproduce the symbol -- plus agreement with the name the compiler recorded
  in its own `.ndi` debug-mapping files, 2,115 of 2,115. The mangling is not injective in
  two places, and both are documented rather than papered over: `mangle` drops an
  underscore before a digit, and `result` contains `lt`, so a greedy decoder reads it as
  `resu<`. What rules the second out is that Nim names have a grammar.

- **Free Pascal symbol names.** The rules are transcribed from the compiler's
  `make_mangledname`; the property is re-assembly, and it holds for all 236,570 readable
  symbols in the 1,074 object files of the shipped 3.2.2 runtime and packages.
  Independently checked against `ppudump`. Case is not recoverable -- Pascal is
  case-insensitive and the compiler upper-cases before mangling -- and that is stated
  rather than hidden.

- **Borland/Embarcadero Delphi symbol names.** A different scheme from Free Pascal's,
  `@Unit@Class@Method$qqrv`, shared with C++Builder. Transcribed from Embarcadero's
  `unmangle.c` -- the unmangler TDUMP, the linker and the debugger run -- because there
  is no Delphi compiler on the platforms this package is developed on. Spelling is what
  that unmangler prints, including C++ `::`. Microsoft's 32-bit `__fastcall` C decoration
  `@name@N` is refused. Checked against that unmangler's own vectors and against a dump of
  the real `tdump.exe -q -um` over the export tables of real BPLs and C++Builder DLLs:
  11,363 of 11,363 Delphi names exact, with the 10 MSVC `@name@N` decorations sitting next
  to them refused. That dump is checked in as `tests/conformance/delphi-tdump.txt` and
  replayed in CI, with its expected column being the reference's output rather than this
  library's own reading. Several defects showed up only against it: conversion operators
  (`$o`) consumed the following `$` so `qv` looked like junk in the name; the calling
  convention was inserted in front of the whole name rather than after the `__linkproc__`
  marker, which is where the unmangler puts it; and two rewrites of the finished spelling
  -- collapsing the duplicated qualifier the unmangler really does print, and hoisting
  `__fastcall` to the front afterwards -- moved 692 real exports away from the reference
  and are gone. The spelling is now whatever the transcription produces, unedited.
  Those tables exercise 75% of the parser; the constructs they never produce are covered
  separately by `tests/conformance/delphi-constructs.txt`, 53 hand-built names
  corroborated against the independent Ruby port of the same unmangler rather than
  against TDUMP -- weaker evidence, kept in its own file and labelled as such.

- **Go symbol names.** A new scheme, registered like any other -- `core` was not touched.
  Go escapes a `.` that falls after the last `/` of a package path, so
  `example.com/m/v2%2e5.T.M` does not split into package and name where the raw text
  suggests; the rules are transcribed from Go's own `cmd/internal/objabi/path.go`. Both
  directions are implemented, because that is what makes the decoder checkable without a
  reference: re-escaping a decoded path must reproduce the bytes the linker wrote.
  Verified over all 30,733 Go symbols in the shipped toolchain.

- **A worked `parse()` example**, `docs/analysing-a-binary.md`, taking one real question
  through the tree against the system libstdc++ and measuring what the regular-expression
  version of the same question gets wrong. Its code and its numbers are executed by the
  test suite, so the page cannot drift from the library.

- **Three `DF` productions that were read as one.** `DF <n> _` is `_FloatN`, but
  `DF <n> x` is `_FloatNx` -- the `x` *is* the terminator, and there is no `_` after it --
  and `DF16b` alone is `std::bfloat16_t`. Reading `x` as an optional flag before a
  required `_` refused every `_Float32x`, `_Float64x` and `bfloat16_t` in the shipped
  libstdc++.

- **GNU's space before a template argument list whose name ends with `<`.** `operator<<`
  instantiated at `int` reads `operator<< <int>` in gnu style, for the same reason
  `Foo<Bar<int> >` does: three angle brackets in a row. 32 names in libstdc++.

  Both were found by checking against the reference over the *whole* library rather than
  over the recorded sample, and neither could have been found against llvm-cxxfilt 18,
  which reads none of the `DF` forms at all.

- `demangle.parse(..., style="gnu")` now spells `Dn` as `decltype(nullptr)`, which is
  what GNU c++filt writes; LLVM's `std::nullptr_t` remains the default. Found by
  `tools/differential.py --cross`: no name in the gnu corpus carried a `Dn`, so nothing
  had ever asked.


- **Expressions are structure, not text.** `decltype(a + b)` reached the tree as one
  opaque node, so a caller wanting the operands had to parse C++ back out of a string.
  The parser now reports them through a new `Builder.expression(form, parts)` method:
  `form` names the shape (`binary`, `conditional`, `call`, `sizeof`, `cast`, `new`, and
  the rest) and `parts` interleaves the production's fixed text with its operands'
  handles. `core.ast` gains an `Expression` node with an `operands` view. Brackets are
  parts, so a parenthesised operand stays reachable instead of being glued into text.

  One method rather than one per operator: the parser already owns operator spelling,
  which comes from tables that exist to be checked against the ABI, so what is left for
  a builder to decide is structure.

- **Rust `parse()` returns a tree.** A Rust symbol was a single `raw` node, so `walk()`
  and `find()` saw nothing below the root. It now comes back as a `symbol` holding a
  `path` of `name` components, with `impl`, `namespace`, `template`, `type` and
  `literal` nodes for what a path carries. An impl names its self-type and its trait as
  fields, a closure carries its disambiguator, and the legacy scheme's hash is kept
  although it is still not spelled.

  The v0 printer now emits into a *sink* rather than concatenating a string: `TextSink`
  joins the fragments, `TreeSink` remembers where each production began and ended. There
  is one traversal, so a tree renders to exactly what `demangle()` returns by
  construction rather than by agreement. Verified over all 5,738 Rust names in the
  corpora: text byte-identical to before the change, every tree spelling identical to
  its text, and no name left as a bare leaf.

- **`signature()` and `Signature`: the parts of a name, in one shape, for every scheme.**
  A disassembler labelling a call site wants the base name without its namespace; a
  cross-reference wants the namespace without the base name; a signature matcher wants
  the parameter types. Splitting the spelling gets all three wrong the same way, because
  `::` and `.` and `,` occur inside template arguments and operator names as well as
  between the parts a caller means.

  The split is done on the tree. C++ builds a declaration and the fields are read off
  it; Swift, D, Go, Nim, Free Pascal and Delphi build a node that *is* its own fragments
  in output order, so `parts` says which `.` separates two components and which is
  inside a name. `ops..` is the module `ops` and the operator `..`;
  `Foundation.FileHandle.(_check in _2DF8)()` opens two brackets and only the second is
  a call. Text is the last resort, and there it counts brackets and leaves a phrase --
  `inout Swift.Int`, `operator new` -- whole rather than splitting it at a space.

  `namespace` + the scheme's separator + `base_name` spells `qualified_name` exactly,
  checked over every checked-in corpus under both styles: 74,875 names. What each scheme
  records differs and the fields say so rather than guessing -- a Rust path carries no
  signature, so its `parameters` is `None`, which is not `()`.

- **`demangle -p`, `--base-name` and `--no-return-type`**, over `signature()`. `-p` is
  `c++filt -p`, and over libstdc++ and the gnu corpus the two agree on 6132 of 6213. The
  81 are deliberate: `c++filt` strips the parameter list from the outermost declaration
  only, so a thunk keeps its target's, and it drops a `[clone .cold]` suffix while
  keeping `@@GLIBCXX_3.4`. This strips throughout and keeps both, because a filter over a
  symbol table should not quietly discard part of the symbol.

- **JNI native method names.** `Java_com_example_Foo_bar__Ljava_lang_String_2` is
  `com.example.Foo.bar(java.lang.String)`. A `native` method is called through a C
  function whose name encodes its class, its name and -- where it is overloaded -- its
  parameter types; Android ships them by the thousand and nothing else reads them, so
  the usual way is by eye. Neither binutils nor LLVM demangles these, and neither does
  Ghidra or IDA.

  It is the one scheme here whose encoding is written down *normatively* -- the JNI
  specification's "Resolving Native Method Names" -- rather than having to be
  transcribed from a reference implementation. What the encoding does not carry is the
  boundary between package, class and method: all three are joined with `_`, and `/` is
  also `_`. So the spelling puts the whole path in one run and the tree does not claim a
  structure the name does not have.

  The prefix is not treated as proof. A name must also decode -- a declaring class as
  well as a method, and a valid JVM descriptor where a signature is present -- so
  `Java_helper` is left alone. Over the 75,414 names in the checked-in corpora and
  262,845 distinct symbols from 120 system libraries, it claims none.

- **`signatureb`**, joining `demangleb`, `demangleb_strict`, `parseb` and `detectb`. A
  symbol table holds bytes and they are not reliably UTF-8; every entry point has a bytes
  form so reading one does not mean guessing an encoding first.

- **C++20 and C++23 Itanium productions**: module names (`W`, `WP`, `_ZGIW`),
  requires-clauses and requires-expressions (`Q`, `rq`, `rQ`), fold expressions, vendor
  expressions, explicit object parameters (`NH`), designated initialisers, subobject
  references, pack indexing, constrained placeholders, declarator-placed parameter
  names, `objcproto`, template parameter objects (`TA`), and `char` arrays spelled as
  string literals.

- **Rust pattern types and splat arguments**, and rustc-demangle's own `#[test]` vectors
  as a corpus.

- **Swift 6 and later**: the lowered function type, value generics, coroutine accessors
  and coro thunks, called-once functions, isolated deinit, suppressed conformances, the
  no-value-witness outlined operations, and Swift's own `manglings.txt` as a corpus --
  every vector in it. The last eight needed four more function-signature specialisation
  kinds (an escaping closure, a closure the same as an earlier argument, propagated
  structs, and `p` becoming a *run* so one argument can carry several constants),
  arguments the optimiser dropped, `Tfr` representation changed, the `$e` Embedded Swift
  prefix, macro expansion source locations, pack protocol conformances, and an opaque
  result type's conformance. Each was transcribed from swiftlang/swift's own
  `Demangler.cpp` and `NodePrinter.cpp`; fitting a grammar to eight examples is how a
  demangler with no wrong spellings starts having them.

- **MSVC wide and multi-byte string literals**, and the truncated ones. `??_C@_1...` is
  `L"wide"`; a narrow literal's character width is not in the encoding, so the
  reference's guess from the trailing and embedded nul bytes is transcribed here.

### Performance

- **Three schemes stop scanning a name one character at a time in Python.** The same
  shape in three places, each on a path every symbol of that scheme takes.

  MSVC refuses a decorated name holding a control character, written as
  `any(char < " " or char == "\x7f" for char in name)` -- a generator resumed once per
  character, at three call sites. As one compiled scan it is 7.8x cheaper on a
  64-character name, and **10.2%** off the MSVC corpus.

  Swift's `_record_words` splits every identifier into the words a later one may refer
  back to, calling `_is_word_end` and `_is_word_start` per character: 322,000 calls to
  the first alone over the Swift corpus, the largest single item in its profile, each an
  interpreter frame around one comparison. Written out, the splitter is 1.65x faster and
  the corpus is **5.3%** faster. Checked against the original on 400,000 random
  identifiers: the same split every time.

  Rust's `_is_hex` and `_is_symbol_like` are a `str.strip` and a compiled match now.
  All three were checked for equivalence over 200,000 random strings including
  non-ASCII, surrogates and control characters.

- **The tree builder stops paying for generators.** `sum(node.size for node in nodes)` is
  a frame resumed once per element, and `AstBuilder` asks it of every qualified name,
  every template argument list, every parameter list and every pack -- seven times per
  name over the Itanium corpus. Measured at 234ns for three nodes against 68ns for the
  loop that replaces it. 2.2% off `parse()`. `spelling.py` had already made this argument
  about its joins and the three sites here had been missed, along with four in the
  Itanium parser.

- **The Itanium reader is 7.4% faster on the project's own corpus and 10.2% on 217,730
  real symbols, with byte-identical output.** Six changes, each measured by alternating
  two worktrees and taking the median of nine timed rounds per process -- the machine's
  run-to-run spread is wider than several of them individually, and two trees measured
  in turn cancel it. Identical trees measured that way come out at 0.993 and 1.005.

  `Reader.peek()` takes no argument. It is called around fifty times per name, more than
  anything else in the package, and CPython charges for a default it then has to bind;
  the offset form is now `ahead(n)`. Worth 3.3% alone. `Reader.length_prefixed()` reads a
  `<source-name>`'s length and the characters it counts in one frame instead of three.
  `_type`'s dispatch chain is ordered by how often each arm is taken, measured over those
  217,730 symbols: a nested name is a third of every type read and a substitution a
  fifth, and both had to fall through fifteen character comparisons. `prefix_component`
  gets the same treatment through one membership test, since three components in four
  are a length-prefixed name. `cv_qualifiers` asks one lookahead before consuming
  anything and returns a precomputed tuple. The bounds every production checks are read
  from `limits` once at construction.

- **The detection path, which most symbols in a real binary never get past, is 10.9%
  cheaper.** `split_decorations` is called once per name rather than once per candidate
  scheme: its answer depends on nothing but the name, and for a name carrying no ELF
  version suffix -- almost all of them -- there is nothing for any plugin to ask again.
  Over a table of ordinary C identifiers that is 3.4 interpreter frames per name down to
  one. `get_style` writes out `_table()`'s own fast path, `_keep` is inlined, and
  `_resolve` is not called when no language was named.

- **Rust's v0 reader dispatches a path and a type by what the corpus actually holds.**
  Both the printer and the skipper reached a `<type>` that is a path by falling off the
  end of their tag chains, and `I` and `N` are 58% of the types in the Rust corpus; one
  membership test settles them. The path chains are reordered by the same measurement.
  Between 1% and 5% depending on the run, which is not cleanly separable from the
  machine's own spread -- kept because it is a strict reduction in work and provably
  output-identical.

- **The benchmark checks the corpus it timed against the corpus the baseline timed, for
  every phase.** It asked that of `structured` alone, and the cold corpus -- the one the
  headline figure comes from -- quietly lost four names without anything noticing.


- **Nim's detection is 3x cheaper on a name that is not a symbol.** This scheme declares
  no first character -- a Nim symbol is an ordinary C identifier -- so it is offered
  *every* symbol a caller has, and it was half the cost of detection across all six
  schemes that see a lower-case name.

  Its screen is two necessary conditions, `"__" in name` and a `_u?[0-9]+$` regular
  expression, and both must hold. The regex ran first, so every name with no `__` at all
  paid for a `search` whose `$` anchor does not stop it trying each position on the way.
  Swapping them changes no verdict -- checked on every name of both corpora below -- and
  the membership test is one C-level scan:

      synthetic non-symbols   0.484us -> 0.161us   (3.0x)
      real libstdc++ symbols  0.501us -> 0.342us   (1.5x)

  It wins on real symbols too, despite 39% of them carrying a `__`, because the other 61%
  now stop at the membership test. Detection over the six schemes goes from 1.029us to
  0.783us a name, and the whole negative path -- names that are not mangled, the majority
  in any real symbol table -- is about 7% faster.

  A wider change was measured and rejected: a declarative substring screen on
  `LanguagePlugin`, letting the registry skip a plugin without calling into it. Pure call
  overhead is 35% of detection cost, so the ceiling is real, but the three schemes that
  could use one are worth ~0.1-0.15us between them, which is under 4% of a call and below
  the benchmark's own 8% noise floor. A permanent public field is too much to pay for
  that, and gnuv2 needs a richer predicate than a substring anyway: 17 of its vectors
  carry no `__`, being the `_3RNG$singleMantissa` and `_$_10BitmapComp` marker forms.


- **Detection screens on the first character.** A `LanguagePlugin` may declare the
  characters its names can begin with, and the registry then never offers it a name that
  starts otherwise. With eight schemes registered, labelling names that are not mangled
  at all costs less than it did with five (65 against 73, machine-relative), where asking
  every scheme would have cost 100. A scheme that declares nothing is always offered, so
  this changes nothing for one that does not opt in, and `tests/test_core.py` checks each
  declaration against every corpus rather than trusting it.

- **Itanium demangling is 18.5% faster**, and MSVC 9.4% and Rust 4.4% with it, from a
  profile-guided pass the parser had never had. Nothing in it changes a grammar; the
  spelling of all 290,489 symbols in the shipped libstdc++, libLLVM and libclang-cpp is
  byte-identical before and after, in both styles.

  The parser's own share was interpreter frames around a few bytecodes: the recursion
  guard, entered and left 76,662 times over the corpus to add one to an integer and take
  it away again, is written out at its seven sites; `template_arg` asks one lookahead
  where it asked five to reach the common case; the loops that end at `E` ask `peek`
  once rather than `eat` and then `eof`; `Reader.expect` no longer reaches its test
  through `eat`. In `core.spelling` the joins take list comprehensions rather than
  generator expressions -- a generator is a frame resumed once per element, 79,000
  resumes for 23,000 `qualified` calls.

  Two of the larger wins were not in the parser at all. `SpellingBuilder.decorated` and
  `ast.Node.spell` each carried an `import` *inside* the function, executed per call.
  And detection turned out to be 18.5% of what an Itanium name cost -- not the 1.45%
  recorded when the measurement was made over a corpus dominated by cheap MSVC names and
  before three more schemes landed. Half of that was `registry.candidates` taking a lock
  twice, through two more frames, to reach one dictionary lookup; it reads its cache
  directly now, which is sound because the values are finished tuples and `register`
  discards the whole dictionary rather than editing it. Most of the rest was Nim's
  `detect`, which -- having no prefix to key on, so being offered every symbol in a
  binary -- ran five anchored regular expressions over each. It now screens on a
  *necessary* condition of the first of them, verified to change no answer over 280,935
  corpus and generated names.

- **Rust demangling is a further 33% faster** (80us to 54us a name over the 5,710-name
  real-world corpus, on top of the 23% below). Nothing clever, and nothing structural:
  the scheme is a port and it kept the reference's shape, where a helper costs nothing.
  Here a helper is an interpreter frame, and these run once per *character* -- `eat`,
  `peek`, `next_func` and the two digit readers between them 1.5 million times over that
  corpus. They are written out at the call sites that are hot, the three `skip_*`
  productions no longer reach their bodies through a wrapper that exists only to
  increment a depth counter, and `<basic-type>` is a module-level dict rather than an
  `lru_cache`d function that rebuilt its table on every miss. Two allocations went with
  them: the punycode decoder's 128-element buffer, which was built once per identifier
  and discarded unread for every ASCII one, and the quadratic `rest = rest[1:]` that
  stripped a legacy length prefix a character at a time.

  Verified by replaying 60,000 mutated, truncated and spliced Rust symbols through the
  library before and after: byte-identical on every one.

- **Rust demangling is 23% faster** (99us to 76us a name over the real-world corpus). The
  structure work had put a `contextlib` context manager around every grammar production,
  which on the text path reaches two no-ops through a generator and a wrapper object; and
  the reader recomputed `len()` of its input in `peek`, `eat` and `next_func`, over a
  million times across 2,000 symbols. Digit decoding is now a table lookup rather than a
  chain of `in`, `islower` and two `ord` calls.

- **`parse()` uses 40% less memory and is about 6% faster.** Leaf nodes are interned,
  keyed by their text: they are 55% of all nodes in a real tree and repeat 49 times over,
  and 15,654 `builtin` instances across the shipped libstdc++ hold 32 distinct spellings.

- The benchmark corpus now spans every conformance corpus and all four schemes, 14,041
  names rather than 887. The old sample was dominated by cheap MSVC names and flattered
  the cold figure by roughly 3x.

- **A parameter is asked its size, not its spelling.** `void`-only parameter lists were
  detected by rendering each parameter and comparing the text, on every function.

- **`tools/mutate.py`, which damages real symbols and asks the reference about the
  wreckage.** `tools/enumerate.py` counts short strings, and that is the wrong length
  for everything that only appears once a name is long: a substitution referring back to
  a component built earlier, a template argument list three deep, a return type that is
  itself a function pointer. No alphabet is small enough to reach those by counting.
  This starts from the 640,892 checked-in symbols instead and truncates, deletes,
  duplicates, transposes, substitutes and splices them, so a mutant lands *near* the
  emitted space rather than in the grammar's cheap corners. It shares `ACCEPTED` with
  the enumerator -- those rules say why a reference's answer is not evidence, and that
  does not depend on how the name was found -- and adds two mechanisms of its own:
  `RESCUE`, which asks the reference about a substitute name where it cannot read the
  one in hand for a known reason, and `SECOND_OPINION`, which asks another reference
  about the same name. The draw is seeded, so a failure reproduces exactly, and the
  divergence count is pinned in both directions rather than driven to zero -- the three
  still open are named in the tool's docstring with why each is. Twenty-eight defects came
  out of the first three sittings with it, in four schemes; all twenty-eight are below.

- **`tools/rustc-demangle-reference/`, so Rust has its own reference on this machine.**
  `llvm-cxxfilt` and `c++filt` each carry their own Rust reader -- LLVM's is a port of an
  older `rustc-demangle`, binutils' is independent of both -- so neither of them is the
  implementation `src/demangle/schemes/rust/` is a port of, and where the three disagree
  neither settles it. This is a twenty-line front end over the crate itself, answering
  one spelling per line the way the C++ demanglers do; `tools/enumerate.py` and
  `tools/mutate.py` use it when it has been built and fall back to `llvm-cxxfilt` when it
  has not. Against `rustc-demangle` 0.1.28 this library now spells 5,752 of the 5,753
  distinct Rust symbols in the corpora identically, and the one that differs is the
  `Display` impl reporting a trailing `@@16` separately rather than printing it --
  `rustfilt` prints `foo@@16` for that name too.

### Fixed

- **MSVC: a conversion operator to a pointer-to-member was bracketed as if it were one.**
  `??BFoo@@QEAAPEQBar@@HXZ` -- `struct Foo { operator int Bar::*(); }`, which is ordinary
  C++ -- came back
  `public: int Bar::* (__cdecl Foo::operator int Bar::*)(void)` where the reference writes
  `public: int Bar::* __cdecl Foo::operator int Bar::*(void)`.

  The renderer decided whether a function was being written as a *pointer's pointee* --
  which is what says where the calling convention goes -- by matching `Owner::*` in the
  declarator's text, and a conversion operator's own name ends in exactly that when it
  converts to a member pointer. Anchoring the pattern harder would not have saved it: a
  template owner puts a space and a comma before its `::*`. The indirection node knows it
  is rendering a pointee, so it says so now and the pattern is gone. The shape that must
  still bracket -- a conversion operator returning a *function* pointer -- is unchanged,
  and a plain function returning a member pointer was always right.

- **MSVC: a wide string literal lost a character, and a bound that was written down was
  never applied.** Both are in `??_C@` names and both were found by running the mutation
  fuzzer deeper than CI does -- 150,000 mutants against its 20,000.

  The reference drops the character sitting at the *declared* terminator offset, counting
  the declared byte length down two at a time; this dropped the last character decoded.
  Those agree only when the encoder wrote exactly what it declared, and it writes at most
  32 bytes and declares the true length -- so every wide literal between seventeen and
  thirty-two characters long lost its sixteenth character.
  `??_C@_1CK@GINHBNC@?$AAa...?$AAp@` came back `L"abcdefghijklmno"` where the reference
  says `L"abcdefghijklmnop"`. Read out of `demangleStringLiteral` rather than inferred
  from the answers.

  `_LITERAL_MAX_DECODED` was defined, documented as the reference's own cap, and never
  referenced. The reference refuses a narrow literal past 128 decoded bytes; this read
  200 of them happily. The boundary is now exact at 128 and 129.

- **`--no-return-type` silently did nothing to a return type that wraps the declarator.**
  It cut the return type off the front of the spelling, and `int (*g<int>(int))(int)` --
  a function returning a pointer to a function -- has no prefix to cut, so the flag
  reported success and changed nothing. This file already warns that a silently ignored
  flag is worse than an error, and MSVC had already met the same shape and answered it
  with a scheme option; the Itanium tree now answers it directly, by spelling the same
  function node with nothing where the return type was. Checked against libiberty's own
  `DMGL_RET_DROP`.

- **Three documentation defects that a passing build had been reporting all along.**
  `mkdocs build --strict` fails on warnings, and mkdocs emits these at INFO, so they
  printed on every green run and were scrolled past: a page the nav never listed (the
  alias stub for `analysing-a-binary.md` -- its twin was declared in `not_in_nav` and it
  was not), the README's `[NOTICE](NOTICE)`, which is a repository file rather than a
  page of the site, and, in the ROADMAP, a C++ lambda written `[](auto &x)` in an
  indented block, which Markdown reads as a link with no text pointing at `auto &x`.
  `validation:` in `mkdocs.yml` now promotes an unresolved link, an unlisted page and a
  bad anchor to warnings, so the next one turns the docs job red instead of printing.

  Promoting them surfaced a fourth: `Node` was rendered on both reference pages, which
  gives `mkdocs-autorefs` two primary URLs for one class and makes every cross-reference
  to it pick one at random. It has one home now.

- **Four public names that were documented nowhere.** `Decorated` and
  `register_language` are exported from the package, and no page rendered either; the
  Ada and JNI schemes are registered, tested and pinned, and `docs/reference/schemes.md`
  had no section for them. JNI was also missing from the README's headline, from its
  conformance table -- where it is 50 / 50 -- and from the distribution's own
  description, which is the summary line PyPI shows.

- **Three defects CI found the moment it could run again.** The Actions quota had been
  exhausted for five commits, so every job failed in two seconds with no logs; the first
  real run afterwards was red for three separate reasons, none of them the demangler.

  - `tests/test_ada.py` asked a shell for the machine's shared libraries. On a Windows
    runner `bash` is `C:\Windows\System32\bash.exe`, the WSL launcher, which with no
    distribution installed writes its complaint to *stdout* in UTF-16 -- decoded as text,
    `'W\x00i\x00n\x00d\x00o\x00w\x00s\x00'`, which passed the "did I get a listing"
    guard and reached `subprocess` as a filename with NUL bytes in it. It globs the two
    directories now, which needs no shell and answers nothing on the platforms that do
    not have them.
  - `tests/test_architecture.py` located the corpora by walking up from
    `demangle.__file__`, which reaches `tests/` only in an editable install pointing at a
    checkout. From the sdist the CI job builds and installs, it landed in site-packages
    and raised `FileNotFoundError`. Anchored on the test file, like every other test in
    the suite.
  - Two `ty` findings that had never been through the type checker in CI: `pstats.Stats`
    sets `total_calls` in a method typeshed does not declare, and `ctypes.windll` exists
    only on Windows. Both are now stated as the deliberate exceptions they are, with the
    reason next to them.

- **Swift: nine manglings the scheme had no production for.** Diffing the node kinds
  this scheme builds against the compiler's own `DemangleNodes.def` named the gaps, and
  each was then put to the reference rather than guessed at: `TTI` the identity thunk,
  `WOg`/`WOi`/`WOj` the three outlined enum-payload operations, `XSA` the inline-array
  sugar, `RV` a value generic parameter (`let N: Int`), `Tkmu`/`TKMA` the key path
  method thunk helpers, and `fMb`/`fMq` the body and preamble macro roles. Every one of
  them was a name the reference reads and this handed back unread.

  Three of those needed more than a table entry. The outlined enum operations read a
  case index the reference does not spell -- reading it is what makes the cursor end
  where it should. A value parameter's marker is read by the reference *one child too
  high*, so it prints `let A` and never the `: Int`; reading past the end is null there
  and an IndexError here, which refused the whole name until the two were made to agree.
  And `Tkmu`/`TKMA` make the `K`/`k` that introduced them stop mattering.

- **Swift: three spellings that were the reference's and are not any more.** `TZ` is a
  *checked* `@objc` completion handler, not a `predefined` one; a `memberAttribute` macro
  is spelled as one word, because the words in those spellings are the role names from
  `swift/Basic/MacroRoles.def` verbatim; and `CompileTimeConst` is now `CompileTimeLiteral`.
  The first two are wrong output, the third only a name.

- **Swift: `isSimpleType` was missing four kinds, so sugar bracketed what needs no
  brackets.** An integer, a `Builtin.FixedArray`, a `Builtin.Borrow` and the inline-array
  sugar each spell themselves with nothing a suffix could bind to, so `$_Sg` is `0?` and
  not `(0)?`. Found by the mutation fuzzer.

- **Swift: the node-kind registry had drifted and nothing read it.** `ALL_KINDS` mirrors
  `DemangleNodes.def` and was defined, exported and never used: eight kinds the demangler
  builds were missing from it, `Weak`/`Unowned`/`Unmanaged` among them, which the
  compiler's file names indirectly through `swift/AST/ReferenceStorage.def`. It now
  matches upstream exactly -- one deliberate extra, `MetatypeParamsRemoved` -- and a test
  walks every tree the corpus produces and fails on a kind that is not in it, so it
  cannot drift again in silence. That test found two of the eight on its first run.

- **Swift: an autodiff subset-parameters thunk with nothing to thunk was spelled as a
  thunk for nothing.** The four trailing children of the node are the function kind and
  three index subsets, and at least one ahead of them names the thing being thunked.
  `$sTJSdSSSpSrSUSP` has none, so the walk back through the children ran off the front
  and the "from" clause came out empty: a complete-looking declaration for a name that
  says nothing. Upstream guards the same count -- 5.10.1, which did not, takes its
  printer down with `std::bad_alloc` on this name, which is why it exists in
  `manglings.txt` at all. Found by building the reference and diffing the vector file
  against it.

- **Swift: a dependent root protocol conformance ran the conforming type into the
  protocol.** The reference writes `" to "` between the two children of
  `DependentProtocolConformance{Root,Associated,Inherited}`; this wrote nothing, so
  `#0 A to lib.P` came out as `#0 Alib.P`, which reads as one name. Found by the
  mutation fuzzer against the new reference; no corpus vector reaches the shape.

- **Swift: `isolated` and `sil_implicit_leading_param` on a lowered parameter.** The
  reference spells a parameter's markers when the node has exactly three children or
  exactly four, and at five or more spells none of them -- so `$sBAIgHgIL_BAIegHgIL_TR`,
  which carries both, prints neither, while `$sBAIeNghHgI_...`, which carries one,
  prints it. This had been read off the first shape alone and both markers suppressed
  unconditionally, which is right for the vectors in the corpus and wrong for every name
  carrying exactly one. Following the child count is what makes all of them agree.

- **An MSVC corpus a compiler wrote.** `msvc-llvm-corpus.txt` is LLVM's own *test* file
  -- vectors somebody chose -- and every MSVC corpus here was derived from it.
  `tools/corpus_sources/msvc/msvc.cpp` is compiled instead, by
  `clang++ --target=x86_64-pc-windows-msvc` at four standards and two optimisation
  levels: 123 real symbols, with vftables, RTTI records, thunks through multiple and
  virtual inheritance, guards, the dynamic initialiser and atexit stubs, the anonymous
  namespace, local scopes and the extended integer types. Two defects came out of its
  first run, both in shapes LLVM's vectors do not carry; both are below.
  `tools/generate_corpus.py` grew `--sources`, `--target`, `--compiler`, `--prefix` and
  `--defects` to do it, and `tests/conformance/msvc-reference-defects.txt` holds the
  three names from that run `llvm-undname` cannot read at all.

- **MSVC: a dynamic initializer's name may be qualified.** `demangleInitFiniStub` reads a
  whole declarator and hands its name to the stub, so `??__Eg@inner@outer@@YAXXZ` is
  `` `dynamic initializer for 'outer::inner::g'' ``. This read the leading identifier and
  refused anything after it -- which is every namespace-scope object with a non-trivial
  constructor, and every function-local static, whose scope is written the same way. The
  qualified name goes *inside* the quotes, where the reference puts it.

- **Itanium: `sizeof...` writes an ellipsis after an operand that is not a pack.**
  `SizeofParamPackExpr` prints its operand through a pack expansion, and an expansion
  that finds no pack in what it printed writes a `...` after it -- the same rule that
  makes `sp fp_` read `fp...`. So `sZ` over a parameter bound to a pack spells the
  members, and over anything else spells the operand and an ellipsis:
  `sizeof...(int...)` for a `T_` bound to `int`, and `sizeof...(T...)` inside a
  requires-clause, where the parameter is spelled by its own mangled name and nothing is
  bound at all. This wrote neither. Clang emits the second for any constrained variadic
  template.

- **The Itanium corpus at C++20 and C++23.** `tools/corpus_sources/modern23.cpp` adds
  constrained templates and requires-clauses, coroutines, the defaulted spaceship,
  abbreviated function templates, `auto` and class-type non-type template parameters,
  deducing `this`, the multi-argument subscript and the static call operator; `c++23`
  joins the standards every source is compiled at. `itanium-real-world.txt` goes from
  279 names to 318 and the GNU-style one from 300 to 311, with coroutine frames,
  `Tk`-constrained parameters, `Q` requires-clauses, `constinit` and `thread_local`
  among what is new. The `structured` benchmark walks that corpus, so its baseline is
  re-recorded over 636 names rather than 558; the mutation pin moves with it too, because
  the same file is a mutation seed and a bigger seed set is a different draw.

- **Itanium: a constructor repeated a class name cut short.** `Foo<int>::Foo` drops the
  template arguments and the ABI tags the class name carries, and the cut was made by
  searching the *spelling* for the first `<` or `[`. Every class named by an operator has
  one of those inside its name, so `_ZNssC1Ev` came back as `operator<=>::operator()` and
  `_ZN1XixC1Ev` as `X::operator[]::operator()` -- a constructor of a class the encoding
  does not mention. The name is now taken from the component that was read, before any
  template arguments attached to it, so nothing has to be recognised in the text.
  `llvm-cxxfilt` reads all of these in full; GNU `c++filt` refuses most and answers
  `X::operator[]::X()` for the one it reads. Found by mutation, and the same change fixes
  the reverse ordering in an inheriting constructor -- `CI <variant> <base>` read its base
  type before the class name, so a base that was itself a nested name left its own last
  component standing where the class should be, which is what `c++filt` does today.

- **Itanium: the `F` friend marker was read and then dropped.**
  `<unqualified-name> ::= F <name>` says the function was declared inside the class it is
  a friend of. It was spelled for a source name and an operator, and discarded for a
  constructor, a destructor and an unnamed type -- so `_ZN1AFC1Ev` came back as `A::A()`,
  a different declaration from the one the encoding spells. The two references put the
  marker in different places, so both are followed: `llvm-cxxfilt` writes the word before
  the name, `A::friend f()`, and GNU `c++filt` a bracketed suffix after the name and its
  ABI tags but before its template arguments, `A::f[abi:xyz][friend]<int>()`. That second
  spelling is the new `gnu_friend_spelling` option, on in the GNU style.

- **Itanium: a fold expression printed llvm's spacing under the GNU style.** GNU `c++filt`
  writes no spaces around the operator or the ellipsis -- `(...+(1, 2))` -- and brackets
  the initialiser of a binary fold by kind rather than by precedence, the same rule it
  applies to every other operand, so a literal initialiser gets brackets and a function
  parameter does not: `((9)+...+(1, 2))` and `((1)+...+{parm#1})`. This wrote neither
  half, printing `(9 + ... + (1, 2))` in both styles.

- **Itanium: a cv-qualified function type reached through a substitution.** Both
  references spell one written out as `void () const`; reached through a `<substitution>`
  each contradicts itself -- `llvm-cxxfilt` answers `void  const()`, moving the qualifier
  into the declarator and doubling a space, and `c++filt` answers `void ( const)()`. This
  spells the substituted type the way both spell the written-out one, which is now
  pinned in `tests/test_types.py` and carried as an `ACCEPTED` rule in
  `tools/enumerate.py` with the reason.

- **A resource limit handed the name to a laxer scheme instead of refusing it.**
  `demangle()` tries the schemes that claim a name in priority order and moves on when
  one fails, and a `LimitExceeded` was being treated as one of those failures. It is a
  different statement: the scheme *did* claim the name and then ran out of the budget the
  caller set. Offering the same text on is how `_ZN11Expressions2f2ILi1EEEvPApsT__i`,
  under a tightened substitution budget, came back as
  `_ZN11Expressions2f2ILi1EEEvPApsT(int)` -- the pre-Itanium scheme reading the mangling
  itself as an identifier and the trailing `i` as a parameter. Nine corpus names did
  this, found by tightening each bound in turn over all 77,749 and asking which came back
  *different* rather than refused. A limit now ends the search: `demangle()` returns the
  name unchanged and `demangle_strict()` and `parse()` raise the `LimitExceeded`. A
  caller who lowers a limit is defending against hostile input, which is the last place
  to start guessing.

- **MSVC leaked its internal limit exception from the type-descriptor branch.** That
  branch sits in front of the `try` that turns `_LimitHit` into `LimitExceeded`, so
  `.?AV?$vector@HV?$allocator@H@std@@@std@@` under a lowered `max_depth` came back as
  `ParseError: msvc parser failed: _LimitHit('recursion depth')` -- the arm `api` keeps
  for a plugin with a *defect*. Wrong exception type, a message accusing this library of
  a bug for doing exactly what the caller asked, and, with the fix above, the one shape
  that would still have fallen through to another scheme.

- **The mutation pin reaches zero, and the last one was the references being behind
  their own test file.** `Z53-[DeploymentSetupController handleManualServerEntry:]E` --
  an Objective-C method standing as a `<local-name>`'s function encoding, which clang
  emits for a C++ template instantiated inside one. Diffing the mutant against its seed
  showed the edit was a two-character transposition inside an identifier, which cannot
  change anything structural: the *seed* is refused by both shipped references too.
  libcxxabi's own `DemangleTestCases.inc` carries two names of the shape with the answer
  recorded, and this library matches both exactly, while `llvm-cxxfilt` 18.1.3 and 20.1.2
  and GNU `c++filt` 2.42 hand back every one unread. So the file the reference is tested
  against says the reading is right and the binaries built from it are behind it, and a
  refusal covering the whole family is not evidence about a mutant of it. `--expect` is
  back to its default: the gate is now "no divergence at all". Zero is not a claim that
  nothing is left -- three divergences outside this draw are still named in the tool's
  docstring.

- **The open D divergence, isolated -- and its description was wrong.** `tools/mutate.py`
  had carried it for several sittings as "a deep chain of `Q` back references round a
  `___dgliteral1`". That was the shape of the *mutant*, not of the disagreement. Diffing
  the mutant against the seed it came from named the edit: one duplicated `_` inside
  `13__dgliteral10`, which leaves the length prefix covering `___dgliteral1` and hands
  the `0` after it to the grammar as the anonymous `<SymbolName>`. The whole of it is
  nine characters -- `_D1a0MFZv`, `a` here and refused by `c++filt --format=dlang` --
  and libiberty reads both neighbours, `_D1a0i` and `_D1a0FZv`, so the refusal is an
  inconsistency inside the reference rather than a rule the grammar states.
  `SymbolFunctionName ::= ... | SymbolName "M" TypeModifiers? TypeFunctionNoReturn` and
  `SymbolName ::= ... | "0"`, so the shape is in the grammar; no compiler writes it. Now
  an `ACCEPTED` rule with that reason, and the mutation pin goes 2 -> 1.

  Shrinking the mutant by deletion had found a *different* shape with the same symptom --
  an `S` template argument opening on a template instance, which the grammar also admits
  and libiberty also refuses. It is pinned in `tests/test_d.py` and deliberately not
  given an accept rule: the draw never reaches it, and a rule that never fires is one
  nobody would notice going wrong. A reproducer that reproduces the symptom is not yet
  the cause.

- **`tools/invariants.py`: the mutants, put to the library instead of to a reference.**
  Some properties have no reference to ask about -- that a style decides a spelling and
  never whether a name parses, that `parse(name).spell()` is what `demangle(name)`
  returns in every style, that `signature`, `demangleb` and `parse().to_dict()` raise
  nothing but a `DemanglingError` on a name `demangle` read. It reuses `tools/mutate.py`'s
  operators and changes the oracle -- and, because none of this needs a reference, it
  seeds from *every* corpus rather than from the five schemes a reference can be asked
  about, so Swift, Nim, Free Pascal, Delphi, Go, Objective-C and JNI are fuzzed here and
  nowhere else. Each corpus's own characters are the alphabet its mutations draw from.
  The first invariant was broken for twelve corpus names when it was written, and
  `--seed 1 --count 20000 --corpus itanium-libcxxabi` reports it on the parser as it
  stood and nothing on the parser as it is, which is what says the instrument works
  rather than that it is quiet. CI runs it beside the mutation check.

- **Itanium: the output style decided whether a name parses.** GNU c++filt substitutes
  the argument bound to a `<template-param>` inside a requires-clause where llvm-cxxfilt
  spells the parameter by its own mangled name, and that is the
  `symbolic_constraint_parameters` option. Under the GNU style a parameter that resolved
  to nothing -- which is most of what clang emits constraints for, since a clause names
  parameters of enclosing templates that are not all in scope -- refused the whole name.
  Twelve names in the corpora read under `--style llvm` and came back mangled under
  `--style gnu`, `std::pair`'s constrained constructor among them, which is what GCC 13
  emits for the real `std::pair`. What cannot be substituted now falls back to the
  spelling the other style uses, and `tests/test_conformance.py` checks the invariant
  over every corpus: a style is a spelling policy and cannot change what the grammar
  accepts.

- **Itanium: a template-id inside a requires-clause installed a `T_` scope.** A clause
  names no entity, so what it mentions is a type mentioned in passing -- but its
  arguments became the innermost template scope, so in
  `Q ... R 11SmallerThan I Li1234E E T S0_ ...` the nested requirement's `1234` was what
  the *next* requirement's `T_` resolved to, and a type requirement naming `T` printed
  `typename 1234`. Only visible under a style that substitutes rather than spells,
  which is why it surfaced with the fix above.

- **Rust: `_R` alone claimed a name that was not Rust's.** `<symbol-name> ::= _R <path>`,
  and every `<path>` production opens with one of seven letters; the screen tested only
  the prefix, so `detect` answered `rust` for CodeWarrior's
  `__RTTI__40TObjOwnerDerivedFromIObj<12CStringTable>` -- a name in this package's own
  corpus. `demangle` fell through to the scheme that owns it and spelled it correctly, so
  only the label was wrong; `detect` is a public answer of its own, and a caller labelling
  a symbol table gets that answer and no second chance.

- **The text filter rewrote Java annotations, Python decorators and Swift attributes.**
  `@Name` is a real Delphi symbol -- Embarcadero's `tdump -um` reads it as `Name`, and 33
  of them are in the corpus -- and it is also `@Override`, `@property`, `@escaping` and
  `@param`. `find_symbols` and `demangle_text` are run over whole files, so
  `@Override public void f()` came back `Override public void f()`, and a Swift signature
  this library had just printed came back with its `@escaping` and `@autoclosure` shaved
  off, and `typeinfo for X const*@@CXXABI_FLOAT128` came back with `__linkproc__
  CXXABI_FLOAT128` where the ELF version had been -- a version suffix this library prints
  on every versioned symbol. What those readings have in common is that the identifier
  survives them whole: all they add is the marker's name, or nothing at all. The caller
  can see the identifier already and cannot see whether it was an annotation, so the
  filter now declines them. A reading that says more is untouched, which is why the 475
  `._OBJC_CLASS_*` names in the corpus are still found. `demangle()` still reads them:
  there the caller has said the word is a name. Pinned by a test over every corpus --
  seven spellings are still rewritten, all of them pre-Itanium names whose demangling
  contains a component that really is symbol-shaped, and a filter over prose cannot be a
  fixed point in general.

- **The call-count instrument counted the `warm` phase cold.** `bench.py --calls`, added
  a few entries below, cleared the result cache immediately before profiling each phase --
  which is the one thing the `warm` phase must not have done to it, since its premise is
  the entries the pass before it left. It reported 120 calls a name where a cache hit
  costs eight, and the fix is to let the priming pass stand. `cold` and `negative` clear
  their own cache inside and were never affected. Found by asking why a cached lookup
  looked like a parse.

- **Delphi claimed fragments of MSVC symbols.** The parser is a port of Borland's
  `unmangle.c` and copies characters through rather than checking an alphabet, so a `?`
  passed straight into an identifier -- and `?` is *the* MSVC marker, with none in any of
  the 11,363 recorded exports. Where the text filter tokenised
  `??R<lambda_1>@?0??define_lambda@@YAHXZ@QBE@XZ` at the angle brackets its token cannot
  hold, what was left came back as `?0??define_lambda::__linkproc__ YAHXZ::QBE::XZ`: a
  Delphi declaration built out of half an MSVC symbol. `detect` refuses a name carrying
  one now; `language="delphi"` still reads it, because there the caller has said what the
  name is. Six of the ten remaining partial readings over every corpus are what is left,
  all of them MSVC and CodeWarrior names the token cannot hold whole.

- **The text filter cut Delphi names in half.** `find_symbols` and `demangle_text`
  tokenise a line before offering the words to the library, and the token held no `%` or
  `#` -- which Delphi writes for a template argument list and a virtual-method-table
  flag. 638 readable names of the corpora came apart, and the pieces that happened to
  read were handed back as symbols: `@%TAutoDriver$24Shdocvw_tlb@IWebBrowser2%@$bnot$xqv`
  reported `@$bnot$xqv` as `operator !() const`, a real declaration belonging to a class
  the fragment no longer names. Both are in the token now. `<` and `>` are deliberately
  still out, though MSVC writes `<unnamed-type-a>` and `<lambda_0>`: objdump spells a
  call target `call 1050 <_ZN3foo3barEv>`, and a token that takes the brackets in is one
  no scheme reads, so the 99 names they would recover cost the symbol in the listing this
  module exists to filter. Measured both ways round, over the corpora and over synthetic
  `nm`, objdump and crash-log lines.

- **Objective-C: detection cost two thirds of what it was.** The screen asked whether
  any layer of assembler decoration leaves `_i_` or `_c_` at the front, and asked it by
  building the candidate list and running a generator over it -- on every symbol in a
  binary, since this scheme declares no first character. Every strip that production
  makes is one or two characters off the front, so the offsets are written out instead:
  1.13us a name over the shipped libstdc++ becomes 0.43, and detection across all the
  schemes offered a lower-case name drops from 3.51us to 3.15. The predicate is
  unchanged, checked against the list form over 301,313 strings -- every corpus name,
  every string up to five characters over a telling alphabet, and 200,000 random ones.

- **Rust: 234,000 fewer interpreter calls over the Rust corpus.** The three `skip_*`
  productions still kept their depth guard in a wrapper around an inner method, which is
  two frames per production on a pass whose whole job is to validate; `namespace` is one
  character and ran 59,000 times through a frame of its own; three quarters of the 82,000
  `opt_integer_62` calls found no tag and returned zero; and half the 78,000 `Ident`
  objects were built by the skip pass to be thrown away. Guard and body now share a
  frame, `namespace` is inlined at its two sites, the two hot disambiguator sites test
  for the tag before calling, and `ident(False)` validates without allocating. Measured
  by call count -- 2,732,768 to 2,464,124, deterministic -- because this machine's
  wall-clock spread is larger than the change: six interleaved before/after runs put both
  at 75-77us per name with 63-82us of noise around it. The reading is unchanged: the full
  suite passes and 20,000 mutants still agree with `rustc-demangle` exactly.

- **A reference defect the exclusion list was not covering.**
  `_Z16templateTemplateIN5outer5inner6HolderEiET_IT0_Li3EES4_` sat in
  `itanium-real-world.txt` with the corrected spelling and was absent from
  `itanium-reference-defects.txt`, so the next regeneration re-recorded llvm-cxxfilt
  18.1's answer for it -- which is what the first regeneration in a while did. It is the
  same `<template-param>` substitution defect as the other nine, and llvm-cxxfilt 20.1
  and GNU c++filt 2.42 both agree with the declaration. Now excluded, so the protection
  the file exists to give actually covers it.

- **MSVC: four more productions a compiler emits.** `??__M` and `??__L` are
  `operator<=>` and `operator co_await`, both written with the double-underscore prefix
  and neither in the table -- the first is C++20's three-way comparison, which clang
  emits for any class that declares one. A signature ends with `Z` *or* with `_E`, which
  marks it `noexcept`: `demangleThrowSpecification` takes either, and expecting the `Z`
  alone refused every `noexcept` function type, `int (*)(int) noexcept` included. A
  deduced return type may be written as a back reference to an earlier one -- `?A?4@`,
  which is what a lambda nested inside another lambda produces -- and reading the
  identifier directly both missed that form and left the back-reference table one entry
  short for every name after it. And `$M <type> <integer>` is an `auto` non-type template
  argument, where the reference spells only the value: `A<42>`, `A<99>` for a `char`,
  `A<1>` for a `bool`.

  All four came from `tools/corpus_sources/msvc/modern.cpp`, added beside `msvc.cpp` in
  the same run. `llvm-undname` 18.1 refuses the `$M` form, so its expectation is 20.1's
  output and it is pinned by name rather than recorded in the corpus; the two versions
  agree on all 764 other MSVC names here, and CI now cross-checks 16, 18 and 20.

- **MSVC: a member function's qualifiers go inside what its return type wraps.**
  `FunctionSignatureNode::outputPost` writes the parameter list and then the quals, so
  they land inside whatever the return type wraps around the declarator. Appended to the
  declaration instead they came out past the wrapping, and
  `?b7@S@@QEBAAEAY01$$CBDXZ` -- a const member returning a reference to an array, which
  `clang++ --target=x86_64-pc-windows-msvc` emits for two lines of ordinary C++ -- read
  `char const (& __cdecl S::b7(void))[2] const`: a const array rather than a const member
  function. The same for a pointer to an array, a function pointer and a function
  reference. They stay on the declaration node as well, because they are how the symbol
  is reached rather than part of its type, and `signature()` and the tree both read them
  off it.

  Found by asking the compiler rather than the fuzzer: the mutation sweep flagged the
  shape, and the symbol that settled it came off an object file.

- **Itanium: only the first pointer to a protocol-qualified `objc_object` is the word
  `id`.** `U <n>objcproto<protocol> <type>` is `objc_object<A>`, and a pointer to it is
  `id<A>` -- `id` *is* the pointer, so it is not written again. Only the first one. This
  collapsed the unpointed form to `id<A>` as well and then handed the same handle back
  out of every `P`, so `PPU11objcproto1A11objc_object` and `PPPU...` came back `id<A>`
  too, where the reference writes `id<A>*` and `id<A>**`.

- **Itanium: an inheriting constructor carries a variant.** `CI1` through `CI5`, the
  same five an ordinary constructor carries; `parseCtorDtorName` requires the digit and
  `llvm-cxxfilt` refuses `CI0`, `CI6` and `CIT` alike. Taking whatever character stood
  there read `_ZN1BCIT1AEi` as `B::B(int)`.

- **MSVC: qualifiers are written in the reference's order, not the order they were
  read.** `outputQualifiers` tests a bitmask, const first, so a type qualified twice --
  a pointee qualifier and then the variable's own, which `?s4@PR13182@@3PCDD` is -- came
  out `char volatile const *` where the reference writes `char const volatile *`. The
  same for a pointer's own: `__unaligned` comes after `__restrict`, on a pointer and on
  a pointee alike. And the test for a qualifier the type already carries is on the
  *trailing* words rather than on the text: asking whether the word appears anywhere
  found one inside a template argument and dropped a `volatile` that belongs to the
  symbol.

- **MSVC: `extern "C"` goes after `static` and `virtual`, not before.**
  `?fn@@$$J0EAAHH@Z` is `private: virtual extern "C" int __cdecl fn(int)`, and this had
  `extern "C" virtual`. Every `$$J` in the corpora is on a free function or an ordinary
  member, where the two orders are the same string.

- **MSVC: five markers read more loosely than the reference reads them.** `$$J0` is one
  literal and the digit is part of it, so `$$J3` and `$$J4` are not names; the pointer
  ext-qualifier run is an optional `E`, then an optional `I`, then an optional `F`, in
  that order and each at most once, so `IE` is not one either -- and `F` was missing from
  that run altogether, so `?h3@@3QEIAHFA`, `int __unaligned *const __restrict h3`, was
  refused; only a pointer points into a class, so `A8foo@@AEHH@Z` -- a reference to
  member function -- is not a type, and the declarator it produced was not a spelling;
  `demangleVcallThunkNode` consumes `$B` and nothing else, so a `??_9` name carrying a
  vtordisp slot was two thunk kinds at once; and `$$Y` names an alias template only where
  a template argument stands, where this took it anywhere and read
  `?f@@YAX$$YURetVal@@@Z` as a parameter called `URetVal`.

- **MSVC: a dynamic initializer's name ends with the variable it runs for.**
  `demangleInitFiniStub` reads the variable, then the `@` terminators the form requires,
  then the function encoding -- there is nowhere for another component to go. Reading one
  made `??__E?i@C@@0HA@e@@QEAAHXZ` into an initializer inside a namespace `e`, with an
  access specifier and a return type the form does not have either.

- **Rust: a bound lifetime runs to `'z` before it starts counting.**
  `print_lifetime_from_index` takes `depth = bound_lifetime_depth - lt` and writes
  `'a' + depth` while `depth < 26`. This carried a `depth` one larger and undid it at the
  letter, which is the same answer for the first twenty-five and not for the rest: the
  twenty-sixth came out `'_26` where the reference writes `'z`, and every one after it
  was numbered one too high.

- **Rust: the `.llvm.<hash>` marker includes its leading dot.** Searching for `llvm.`
  without it deleted text that belongs to the symbol: `_RNvCs1_1a1fllvm.123` has no
  suffix at all -- the reference refuses it, because `llvm.123` is left over and a
  leftover has to open with a `.` -- and this threw eight characters away to read it as
  `a::f`.

- **D: a back reference points at a length-prefixed identifier.**
  `dlang_symbol_backref` reads a `dlang_number` and then that many characters, so what a
  `Q` points at is an identifier and nothing else -- not a `__T` template instance.
  Reading whatever stood there resolved a mutated index onto a whole instance and spelled
  it as a path component, naming it twice:
  `_D3std5range__T6ChunksTAhZQo5emptyMFNaNbNdNiNfZb` came back
  `std.range.Chunks!(ubyte[]).Chunks!(ubyte[]).empty()`. This was 56 of the 119 shapes
  the fuzzer had this scheme reading and the reference refusing.

- **D: an array bound is written with the digits the name carried.** `dlang_type`'s `G`
  case remembers where the digit run began and appends it verbatim, so `G012a` is
  `char[012]` and re-formatting it wrote a different bound. The same rule as an integer
  literal, in the one place it had not been applied.

- **D: `__postblit` is renamed only on a bare member signature.** The reference writes
  `this(this)` where the type is exactly a `this` parameter and an empty D-convention
  signature, and leaves the name alone otherwise: `MFNaZv`, `MxFZv`, `MOFZv`, `MUZv`,
  `MFiZv`, `UZv` and `FZv` are all `__postblit`. "No attributes" was the first reading of
  the rule and renamed six shapes it does not.

- **D: a generated symbol with no path is still one.** `_D6__initZ` has nothing left to
  name once the marker is taken off, and the reference still writes the prefix.
  Requiring a component before it read the marker as an ordinary name and answered
  `__init`.

- **Itanium, `gnu` style: a comma expression has no space after the comma.** GNU writes
  no space around any infix operator -- `(1)+(2)`, `(1)<(2)` -- and the comma was the
  one this wrote with one, so `decltype ((1), (2))` where `c++filt` writes
  `decltype ((1),(2))`. The `llvm` style keeps `decltype(1, 2)`, which is what
  `llvm-cxxfilt` writes. A comma-*separated list* is a different thing and still has its
  space in both styles.

- **Rust: the `.llvm.<hash>` marker includes its leading dot.** Searching for `llvm.`
  without it deleted text that belongs to the symbol: `_RNvCs1_1a1fllvm.123` has no
  suffix at all -- the reference refuses it, because `llvm.123` is left over and a
  leftover has to open with a `.` -- and this threw eight characters away to read it as
  `a::f`. `find` rather than `rfind` now too, which is `rustc_demangle::demangle`'s own
  choice.

- **Itanium: five of the seven `<prefix>` productions are bases and take no prefix on
  the left.** `<substitution>`, `<template-param>` and `<decltype>` can *open* a prefix
  and cannot follow one -- only `<prefix> <unqualified-name>` and
  `<template-prefix> <template-args>` recurse. Reading them anywhere spelled a scope
  inside a scope that cannot contain it: `_ZN1aSt1bEv` as `a::std::b()`, `_ZN1aSa1bEv`
  as `a::std::allocator::b()`, `_ZN1a1bS_1cEv` as `a::b::a::c()` and `_ZN1aDtfp_E1bEv`
  as `a::decltype(fp)::b()`. Every one is a declaration a person would believe, none is
  a name any compiler writes, and both references refuse all of them. At the front,
  where they occur, all three are untouched: `_ZNSt1a1bEv`, `_ZNSaIwE1bEv`,
  `_ZNSt3maxIiEEvv` and `_ZNDtfp_E1bEv` still read. This was 34 of the first mutation
  sitting's divergences in one shape -- a deleted or duplicated character anywhere in a
  long `_ZNSb...` symbol leaves an abbreviation stranded mid-prefix.

- **MSVC: the ARM64EC marker is removed once, not until none is left.**
  `getArm64ECMangledFunctionName` inserts one `$$h` into a name that has none, and
  `getArm64ECDemangledFunctionName` removes the first and no more -- so a name carrying
  two is not one either function can produce, and what is left after removing one still
  does not read. This recursed through the whole rule instead, stripping markers one at
  a time, so `?f@@$$h$$hYAXXZ` came back `void __cdecl f(void)`.

- **D: an artificial symbol is the one that ends in `Z`.** `dlang_parse_mangle` reads
  `__init`, `__vtbl`, `__Class`, `__interface` and `__ModuleInfo` as generated symbols
  that end with a `Z` and carry no type. The `Z` is what makes one, and eating it only
  if it happened to be there read a truncated `_D10TypeInfo_c6__vtbl` as the whole of
  `_D10TypeInfo_c6__vtblZ`. Refusing to fall through was the other half of it:
  `_D3foo6__vtblFZv` is an ordinary function that happens to be called `__vtbl`, which
  the reference spells `foo.__vtbl()` and this read as nothing at all.

- **D: a `this` parameter's qualifiers end at the first `const` or `immutable`.**
  `dlang_type_modifiers` is not the rule a *type* follows -- there each modifier wraps
  the next, and `xx` is `const(const(int))`. On a `this` parameter or a delegate, `O`
  (shared) and `Ng` (inout) recurse while `x` and `y` return, so at most one of the last
  two appears and it comes last. Reading the run the way a type reads it spelled
  `foo.bar() const const` for `_D3foo3barMxxFZv`, and accepted `MxO`, `Mxy` and `Myy`,
  all four of which the reference refuses.

- **D: an anonymous last component does not lend its type to the one before it.**
  `dlang_parse_qualified` skips a literal `0` with a `continue`, which steps over the
  "consume the encoded arguments" that every other component goes through -- so the
  function type after it belongs to a component the reference leaves out of the
  spelling, and the reference does not spell it either.
  `_D4core4sync5mutex5Mutex6unlock0FNeZv` came back `core.sync.mutex.Mutex.unlock()`,
  which says `unlock` is that function; its `()` is somewhere else. Only the last
  component, and only a literal `0`: an anonymous one in the middle leaves the type
  belonging to the component after it, and a back reference that *resolves* to an
  anonymous component is a component that spells nothing rather than one that was
  skipped.

- **D: a template argument is one of the four the grammar names.** `TemplateArgX` is
  `T Type`, `V Type Value`, `S Number_opt QualifiedName` or `X`, and nothing else. A
  bare symbol name -- a length, a `Q` back reference or a `_D` symbol with no `S` in
  front of it -- was read here as well, on the grounds that a compiler emits one where
  the argument's kind is unambiguous from the grammar. It does not,
  `dlang_template_args` refuses one outright, and no name in either corpus -- 1,257 real
  symbols and libiberty's own 366 vectors -- needs it. What it did instead was turn
  malformed names into plausible ones: a mutant that has lost the `S` from `TSQBi...`
  read the back references after it as further arguments, so a qualified name came apart
  into `PackedArrayViewImpl!(float, std, uni, BitPacked!(uint, 11uL), BitPacked, 16uL)`
  -- five arguments where the name has two. An `S` argument whose qualified name spells
  nothing is refused for the same reason: it took a slot and was spelled as one.

- **Itanium: a `<nested-name>` may not end on a data-member or closure prefix either.**
  `<data-member-prefix> ::= <member source-name> [<template-args>] M` and
  `<closure-prefix> ::= [<prefix>] <unqualified-name> M` are both `<prefix>`
  productions, so an `<unqualified-name>` still has to follow before the `E`: something
  is named inside the member or the closure. The `M` carries no spelling and was
  consumed silently, so `_Z1fN1aME` -- "a member of `a`, and here is which one" -- came
  back as `f(a)`, and `_Z1fNSaME` as `f(std::allocator)`. `c++filt` refuses every shape
  of it; `llvm-cxxfilt` reads the ones whose prefix is a source name and refuses the one
  whose prefix is a substitution, which is the same grammar half-applied. The
  substitution half of this rule shipped in the entry below; this is the other half of
  the same production.

- **D: a pointer to a function pointer lost every level above the first.** D spells a
  pointer to a function as `int(char[]) function` -- the word *is* the pointer -- and
  this decided which `P` was that word by looking at the pointee's *spelling*. So the
  outer `P` of `PPUZi` saw a pointee already ending in `function` and absorbed itself
  too: `PPUZi` and `PPPUZi` both came back `extern(C) int() function`, the spelling of
  `PUZi`. `dlang_type` decides from the character after the `P` -- a calling convention,
  and nothing else -- and so does this now. A real druntime symbol shows it:
  `_d_run_main`'s third parameter is `extern(C) int(char[][]) function*`.

- **D: an integer literal is written with the digits the name carried.**
  `dlang_parse_integer` appends the characters it read rather than the number they
  spell, so a leading zero is part of the literal: `Vki024` is `024u` and `Vmi007` is
  `007uL`. This parsed and re-formatted, spelling `24u` and `7uL`. The same rule governs
  the two hex digits of an unprintable character inside a string, which the reference
  copies out of the name -- `\xB2` stayed upper-case there and was lower-cased here.

- **D: a negative value kept its sign only for the kinds that spell their digits.** The
  `N` that marks one is written whatever the kind is, and the two kinds that spell a
  *value* rather than its digits dropped it with the digits: `VaN17` came back
  `'\x11'` and `VbN1` came back `true`, each the positive literal rather than the
  reference's `-'\x11'` and `-true`. Losing a sign spells a different value; the
  reference's spelling is one D source cannot write either, but that is a separate
  thing.

- **D: a template argument with no name is refused.** A bare `0` is the anonymous
  *scope* inside a path, where the reference writes nothing for it. An argument list has
  no such thing, and the empty string took a slot and was spelled as one: `Vln0` came
  back `!(null, )` and `00` came back `!(, )`, each with a visible empty argument. The
  reference refuses both.

- **Rust: a `<base-62-number>` is sixty-four bits wide.** RFC 2603 writes
  `{<0-9a-zA-Z>} "_"` and states no bound, but `rustc-demangle` -- which this scheme is
  a port of -- accumulates into a `u64` through `checked_mul` and `checked_add`, so a
  field whose digits overrun 64 bits is a parse error there and in LLVM's port of it.
  binutils, whose Rust reader is neither, reads such a field by wrapping and answers
  `a[aa303280a73f210e]::f` for a crate disambiguator that cannot exist. This read it
  too. The boundary is now the reference's exactly, checked against it: rustc writes a
  disambiguator that is a truncated 64-bit hash, so nothing a compiler emits is near the
  edge -- this was found by mutating symbols that a compiler did emit.

- **`_Complex` and `_Imaginary` are not cv-qualifiers, and a repeat of one does not
  collapse.** They go through `qualify`, which under the `gnu` style folds a duplicate --
  correctly, for `const` and friends, because `[basic.type.qualifier]` says so. Nothing
  folds a duplicate `_Imaginary`: `c++filt` 2.42 writes `signed char _Imaginary
  _Imaginary` for `_Z1fGGa` and this wrote one of them, losing a word of the name. The
  two styles disagreed with each other about it, too, since only the gnu one collapses
  at all. The flag rides on the tree node as well as the builder call, so a tree still
  spells what the text path spelled -- which puts a `cv` key on a `qualify` node's
  `to_dict()` and a third entry in its `__match_args__`, both of which a consumer
  rebuilding a tree needs.

- **Three more Itanium shapes neither reference reads.** A `<nested-name>` ending in a
  substitution -- `N ... <prefix> <unqualified-name> E`, and a `<substitution>` is not an
  `<unqualified-name>` -- so `_ZNSaEv` came back as `std::allocator()`, `_ZN1aSaEv` as
  `a::std::allocator()` with a `std::` nested inside an `a::`, and `_ZN1aS_Ev` as
  `a::a()`. A run of internal-linkage markers, where the grammar allows one: `_Z1fLL1A`
  and `_Z1fLLL1A` both read as `f(A)`, the spelling the well-formed `_Z1fL1A` has. And a
  `<template-param>` that binds to nothing -- an *empty* argument list, where
  `_Z1fIET_a` read as `auto f<>(signed char)`, and an index past the end of a real one,
  where `_Z1fIiEvT0_` read as `void f<int>(auto)`. The `auto` fallback belongs to the two
  readings that find nothing bound on purpose, a generic lambda's invented parameters and
  a conversion operator's type read ahead of its arguments, and those are marked by where
  the reading *is* rather than by what is in scope, because a lambda's level and an empty
  argument list are indistinguishable from the tables. That rule also changes
  `_Zcv1BIRT_EIS1_E`, a self-referential conversion operator with no declaration to
  spell: it is refused now, as `c++filt` refuses it, rather than answered
  `operator B<auto&><auto&>`.

- **D: a parameter's storage classes are a sequence, not a set.**
  `[M] [Nk] [I[K] | J | K | L] <Type>`: `dlang_function_args` reads each once, in that
  order, and then reads the type. Written as a loop here, it took any order and any
  number of them -- `FMMfZv` came back as `(scope scope float)` and `FIJfZv` as
  `(in out float)`, neither of which is a parameter anything can declare, and `FNkMfZv`
  reordered `return scope` out of the order the encoding puts it in. `I` is the only one
  that takes a second, `in ref`; `IKK` is not a parameter either.

- **D: a `this` parameter with no function type after it.** `M` marks a member
  function's `this`, so a function type has to follow. `dlang_parse_mangle` sets
  `is_function` on seeing it and calls `dlang_function_type`, which fails without a
  calling convention. This read a plain type instead and dropped the `M`, the modifiers
  and the type with it, so `_D4test3fooMf` came back as `test.foo` -- a variable, out of
  a symbol that says it is a member function. Together with the entry below, this takes
  the enumeration differential against `c++filt --format=dlang` from 74,000 divergences
  over 17 million generated `_D` names to 20, and the entry above takes those 20 to
  none.

- **D: a class, struct, enum or typedef type with no name after it was accepted.**
  `C <QualifiedName>` and its three siblings, where the name is not optional --
  `dlang_parse_qualified` reads at least one symbol name and fails otherwise. This
  joined an empty list and returned `""`, so `_D3fooC`, a variable whose type is a class
  with no name, came back as `foo`, and `_D3fooFCZv` as `foo()` with the parameter
  simply gone. `c++filt --format=dlang` (binutils 2.42) hands back every one. The check
  is on how far the cursor moved rather than on what came out: a zero-length component
  is anonymous and spells nothing, and `_D3fooC0` is a name the reference does read.
  Found by enumerating every `_D` name up to eight characters over a grammar-shaped
  alphabet -- 52,052 of the 260,260 this read were names the reference refuses, and they
  were all this one shape.

- **MSVC: a local static guard's number was read signed.** It counts the static the
  guard belongs to within its function, so it has no negative. `llvm-undname` 18.1 reads
  it unsigned and refuses `??_Bx@@5?0`; this read it signed and answered
  ``x::`local static guard'{-1}``, a scope index that cannot exist. Both the plain and
  the thread form. Found by enumerating 40 million MSVC names and asking the reference
  about each one this reads -- of the 306,000 it reads, this and the four below were all
  that differed.

- **A type in expression position was read as one, and neither reference does that.**
  `_expression` ended with a catch-all: whatever was left that could open a `<type>`, it
  read as one. The comment said array bounds and non-type template arguments arrive
  there; instrumented over the conformance corpora and every Itanium symbol this machine
  ships -- 137,561 names -- it fires exactly zero times, because both of those
  productions read their operand themselves. What it did do was give malformed input a
  spelling: `_Z1fDTaE` came back as `f(decltype(signed char))`, `_Z1fDBa_` as
  `f(_BitInt(signed char))` and `_Z1fAa_a` as `f(signed char [signed char])`, none of
  which are things. `llvm-cxxfilt`'s `parseExpr` has no type alternative at all, and
  `c++filt` reads none of them either -- including `_Z1fDTDTfp_EEv`, a `decltype` nested
  inside a `decltype`, which looks like it ought to work and does not. That one had a
  test vector here, in the depth-limit suite, which now uses `-(-(-fp))` instead: an
  expression nested inside an expression, which is what that test wanted and what both
  references read. The expressions that legitimately mention a type are unaffected:
  `DT T_ E` is still `decltype(int)` where `T_` is bound to `int`, `DT ng ng fp_ E` is
  still `decltype(-(-fp))`, and `st`, `at` and `ti` name their operand's type through
  their own codes.

- **Rust: a non-digit where an identifier's length belongs read as a length of zero.**
  `<identifier>` opens with a decimal length and the reference requires one --
  rustc-demangle reads it as `self.digit_10()?`, so anything else ends the parse. This
  read a non-digit as zero and left the character in place, and the `_` that separates a
  length from its text then swallowed it, so nothing was left over for the residual
  check to refuse. What came back was a name with an empty component spelled as though
  it were there and blank: `_RNvC_1f` is a function in a crate with no name and read as
  `::f`, and `_RNvC1CC_` has an instantiating crate that is not a path at all and read
  as `C`. `llvm-cxxfilt` 18.1 hands back every one of these. A length written `0` is a
  different thing and stays legal -- `_RNvC0_1f` is `::f` to the reference too -- so the
  rule is "not a digit", not "falsy". Found by enumerating every `_R` name up to eight
  characters over a grammar-shaped alphabet and asking the reference about each one this
  reads.

- **A literal with no value invented a zero, and the two `nullptr` literals were one
  spelling under `gnu`.** `<expr-primary> ::= L <type> <value> E`, and the value is not
  optional: `_Z1fILaEE` came back as `f<(signed char)0>`, a zero nowhere in the name and
  the same spelling the well-formed `_Z1fILa0EE` has. `Dn` is the exception, and it is
  decided by the two characters written rather than by what they spell --
  `_Z1fILSt9nullptr_tEE` names the same type the long way round and both references
  refuse it. The two `Dn` forms are also two spellings to `c++filt`: `LDnE` is
  `decltype(nullptr)` where `LDn0E` is `(decltype(nullptr))0`, and both are `nullptr` to
  `llvm-cxxfilt`. This wrote `(decltype(nullptr))0` for both under `gnu`.

- **A `void` that arrived by substitution was mistaken for the `v` that means "no
  parameters".** `f(void)` is how the mangling writes `f()`, and both references read
  that by position: the first signature type, if it is a literal `void`, *is* the empty
  list. This asked instead whether every parameter spelled `void` after the fact, which
  is a different question. `_Z1fIvEvT_` is `template <class T> void f(T)` instantiated
  with `void` -- both references spell it `void f<void>(void)` and this spelled
  `void f<void>()`, dropping a parameter that is in the name and answering to no
  reference at all. So did `_Z1fIvEvPFvT_E` inside a function type, and
  `_Z1fIJEEvDpT_v` where an empty pack precedes the `v`. And a list of several voids is
  not an empty one: `_Z1fvv` is `f(void, void)` to `c++filt` and refused outright by
  `llvm-cxxfilt`, where this said `f()`. Every one of these now matches at least one
  reference, and matches `llvm-cxxfilt` wherever it reads the name at all -- the two it
  does not are the two it refuses.

- **A conversion operator's return type was read out of the input, where it is not.**
  It encodes none however template it is -- what it returns is in its name -- and this
  read a type anyway and discarded it, spending the first type of the signature. That is
  invisible while the type in question is the `v` of an empty parameter list, since
  discarding it and spelling `()` from what remained came to the same thing, and wrong
  the moment the operator takes a parameter: `_ZN1ScviEiv` is `S::operator int(int,
  void)` to `llvm-cxxfilt` and came back here as `S::operator int()`. It shared a flag
  with the return type GNU *omits* on the function a local name is scoped by, which is a
  different thing -- that one is in the input and has to be read before it can be
  dropped -- so the two are separate flags now. Found because the rule below refused
  seven libcxxabi vectors that had been passing on the two errors cancelling.

- **A template parameter with no arguments in scope was read as `auto`.** `T_` indexes
  the enclosing `<template-args>`, and a plain function has none, so `_Z1f1AT_` came
  back as `f(A, auto)` -- a declaration a reader would believe, of a type the encoding
  does not contain. Both references hand it back. The `auto` fallback is right for the
  two readings that legitimately find nothing bound, and both of those have something in
  scope: a generic lambda occupies a level even when it declared no parameters, and a
  conversion operator's type is read ahead of the arguments that bind it. Over the
  226,402 names of the corpora plus every Itanium symbol this machine ships, exactly one
  reaches that fallback, and it is a generic lambda.

- **A truncated encoding borrowed the literal that bounds it.** `___Z<encoding>_block_invoke`
  is the one place a parser moves the end of input: a regex says where the encoding
  stops and `reader.length` is shortened to there, so the literal after it must be
  unreadable. `peek`, `take`, `ahead` and `eof` honoured that bound; `expect`, `eat`,
  `startswith`, `peek2` and `remaining` indexed the string and did not. So a
  substitution written at the very end took the `_` of `_block_invoke` as its
  terminator, and `___ZN1a1bES_block_invoke` -- which both `c++filt` and `llvm-cxxfilt`
  leave alone -- came back as `invocation function for block in a::b(a)`. Across the
  Itanium corpora, 4,931 truncated encodings read as though they were whole, in 3,317
  distinct spellings, every one of them looking like a real declaration.

  The overshoot was silent rather than loud because `eof` is `pos >= length`: a cursor
  that had gone *past* the end satisfied the check for having consumed all of it. Every
  method answers against `length` now, and the invariant is asserted directly -- a
  `Reader` that reports any write leaving `pos` beyond `length`, run over the corpus and
  over the same names truncated inside a window, which found 633 violations before and
  none after. Byte-identical on all 563,331 real symbols: nothing well-formed went
  anywhere near this.

  Three lookaheads in the Itanium parser reached past the class into `reader.text` for
  the same answer -- whether an abbreviation is followed by a constructor, whether `gs`
  introduces an allocation, whether a vendor qualifier precedes a function type. This
  literal happens to contain none of the characters they test for, so none of them could
  be fooled by it; they go through a bounded `ahead2` now anyway, because an invariant
  with three documented exceptions is not one.

- **A function signature with no parameter types was read as a declaration.**
  `<bare-function-type> ::= <signature type>+` is one or more, and a template
  specialisation spends its first type on the return type -- a plain function encodes
  none, because overloads cannot differ by it. So `_Z1fIiEi` has a return type and then
  nothing, which is not a declaration of anything; both `c++filt` 2.42 and
  `llvm-cxxfilt` 18.1 hand it straight back, and the reference reads the production as a
  do-while for exactly this reason. It came back here as `int f<int>()`, which is what
  the well-formed `_Z1fIiEiv` says -- two manglings spelled as one name, and one of them
  was not a mangling. The rule counts *types read* rather than parameters kept, because
  a parameter list can legitimately end up empty after being read: `v` on its own is how
  the grammar spells `()`, and an empty pack expansion drops out. Byte-identical on all
  563,331 real symbols. Found by enumerating every Itanium name up to five characters
  over a grammar-shaped alphabet and asking both references about each one this reads.

- **The three pre-Itanium false claims are kept on purpose, and now there is a number
  saying why.** `gnuv2` claims and rewrites three of the 345,601 symbols a stock Ubuntu
  24.04 ships -- `PyInit__lldb`, `PyInit__sre`, `drm_intel_gem_bo_map__wc` -- and the
  obvious next rule is to require positive evidence before auto-claiming a bare
  `name__<builtins>`, the way `schemes/go` declines `fmt.Println`. Measured instead of
  adopted: it would drop 58 of the 458 names in libiberty's own corpus that detection
  claims, among them `overload1arg__Fi` and `polar__Fdd`. A free overloaded function is
  the canonical thing this mangling encodes and has no class, no template and no marker
  by construction, so the rule cannot tell the residue from the corpus -- both have
  empty evidence and a parameter list of nothing but fundamental types. 58 correct
  readings to remove 3 wrong ones is the wrong side of the trade.
  `TestTheThreeItStillClaimsWrongly` pins both sides so the rule cannot be adopted by
  accident.

- **`render()` was a method most node classes had and no class declared.** The schemes
  whose spelling does not fit C++ declarator syntax carry their fragments as text and
  render by concatenating them, so `render()` is what their own nodes use and what
  `spell()` delegates to -- but `core.ast`'s nodes never had it, and neither did four of
  MSVC's. A Rust tree answered `render()` on every node until the symbol carried an ELF
  version suffix, which wraps the tree in a `core.Decorated` that did not, so walking a
  tree and asking each node for its text raised `AttributeError` partway through.
  Defined on `Node` now, as `spell()` with no declarator, which is the same string every
  one of the 57 classes that already had it was returning: checked over all 1,851,583
  nodes of the corpora in both styles. `spell(style=...)` is still the one to reach for,
  because it takes the style the tree was parsed under and this cannot.

  Found by fuzzing the public API surface rather than `demangle()` -- `signature`,
  `demangle_type`, the bytes forms, and the node protocol -- which had not been fuzzed
  before. Nothing else came out of it: `signature`'s own invariants held over 45,000
  mutated names, and so did every entry point's contract.

- **Sixteen kilobytes of nested name bought a second of CPU and 98MB.** Every
  `<prefix>` is a substitution candidate (ABI 5.1.10), so a nested name of N components
  records N entries -- and each entry is the whole prefix, so their sizes sum to O(N^2).
  No single one exceeds `max_output`, which is why that bound never fired: `_ZN` and
  8,190 components of `1a` read in a second and allocated 98MB before returning a
  24KB name.

  The prefixes of one name are now charged against a budget of sixteen times the output
  bound -- a megabyte by default, and it moves with `max_output` for a caller who raises
  it. The worst of the 217,730 distinct Itanium symbols in the shared libraries of a
  stock Ubuntu 24.04 records 10,209 characters against that, and the median is 92, so
  the budget is a hundred times what the largest real name needs. That 16KB name is now
  refused in twenty milliseconds and about a megabyte, and the ceiling does not move as
  the input grows. Every one of the 217,730 demangles to exactly what it did.

- **A Swift name ending in the middle of a specialisation could take the process out.**
  `Demangler.next_char` returned `""` past the end of input without moving, so
  `push_back` -- meant to be its exact inverse -- moved the cursor onto the *last
  character of the name* and the caller read it again. In a loop that is a loop that
  never advances: `demangle_func_spec_param` reads a run of propagated constants and
  puts back the letter that ends the run, so `_T03foo4_123ABTf3psbp` grew one
  specialisation parameter per iteration until the process ran out of memory. Nine
  seconds and 1.5 GB before the OS stepped in; 0.06 seconds and a refusal now.
  `demangle()` is documented never to raise for a string, and what it did instead was
  take the process with it.

  Fixed in `next_char`, so `push_back` is the inverse everywhere it appears rather than
  at the sites someone happened to check: eleven others follow a `next_char` that can
  reach the end. Found by mutation fuzz over every checked-in corpus, run under an
  address-space cap so a runaway allocation reports the name that caused it.

- **The tree could spell a name differently from `demangle()`, in three ways.** The two
  builders read one parser precisely so that they cannot, and each of these was a place
  where one of them knew something the other did not.

  A pack whose one member is an empty pack was empty to `SpellingBuilder` and a pack of
  one to `AstBuilder`, so `_Z1fIJEJT_EiEviT0_N2nn2UpE` printed `f(int, , nn::Up)` through
  the tree and `f(int, nn::Up)` through the text. A pack's *arity* is what an expansion
  ranges across, so the two also disagreed about how many parameters a signature has.

  `array`, `member_pointer` and `vendor_qualify` never learned to distribute over a pack
  -- `_wrap` does it for pointers, references and cv-qualifiers, and those three do not
  go through `_wrap`. Over an empty pack that printed a declarator on nothing: ` [3]`,
  ` enable_if`, ` ::*` for a parameter that is not there.

  Free Pascal's `build` finds everything the spelling puts in front of the qualified
  name by looking for that name in the finished text. A program's unit carries a `P$`
  that the spelling drops, so the search found nothing and the whole lead went with it:
  `U_$P$XLIB_$$_PX_OPEN_F` rendered `XLIB.PX_OPEN_F` where the text path says `program
  variable XLIB.PX_OPEN_F`.

  All three were found by fuzzing, and the test that would have caught any of them is
  now in `tests/test_architecture.py`: the invariant every scheme shares, checked over
  every corpus at once in both styles rather than each scheme over its own. 81,496
  names, zero disagreements.


- **Go: a package path that did not decode to text came back as a string that cannot be
  written out.** `unescape_path` is a faithful port of `objabi.PrefixToPath`, which works
  on bytes; `%89` is a valid escape and decodes to a byte that is not UTF-8, so the result
  reached the caller as a lone surrogate. `demangle()` is documented never to raise, and a
  caller reads that as a promise it can print or serialise the answer -- but
  `"example.com/x/pkg\udc89.Foo".encode("utf-8")` raises `UnicodeEncodeError`, one step
  later and somewhere else. `PathToPrefix` only produces such a name from a path that was
  not text to begin with, which the module system does not permit, so the symbol is now
  refused and comes back unchanged. `escape_path` and `unescape_path` keep their byte
  fidelity, because the round-trip property rests on it.

  The invariant is asserted for every scheme rather than only for Go, in
  `tests/test_robustness.py::TestTheResultIsWritable`: whatever `demangle()` returns must
  encode. Found by offering 60,000 random ASCII strings to the whole registry and looking
  at what came back changed.

- **Pre-Itanium C++ claimed ordinary C symbols.** `g_cclosure_marshal_VOID__INT` came
  back as `g_cclosure_marshal_VOID(int0_t)` and `PyInit__csv` as
  `PyInit(char, short, void)`. Both are naming conventions an analyst meets constantly --
  GLib's generated marshallers are in every GTK binary, and `PyInit_<module>` covers every
  CPython extension whose name begins with an underscore -- and both spellings are things
  no C++ declaration contains.

  Neither is a defect in the grammar, and the grammar is unchanged. `int0_t` is what
  libiberty prints when `I` is followed by something that is not hex: `demangle_fund_type`
  copies at most two characters, runs `sscanf("%x")` over them and prints `int%u_t`
  whatever happened. `_hex_prefix` reproduces that deliberately, and
  `demangle_strict(name, language="gnuv2")` still does, bug for bug, because that
  faithfulness is what the 1,324-vector libiberty corpus measures.

  What changed is *detection*. `_plausible` already refuses `int (CGuiWidget::)(...)` on
  the ground that a spelling which cannot be a declaration is not a reading; two more of
  the same kind join it -- a parameter list containing `int0_t`, and `void` used as one
  parameter among several. Neither costs anything on libiberty's corpus, where no vector
  has either shape. The CodeWarrior scheme reads the same run of type letters out of the
  same C names and picked up `f__Fcsv` as soon as `gnuv2` stopped, so it holds the `void`
  rule too.

  Over the 345,601 symbols in every shared library a stock Ubuntu 24.04 ships, the
  schemes' false claims go from 8 to 3. The three left -- `PyInit__lldb` reading as
  `(long, long, double, bool)`, `PyInit__sre`, and `drm_intel_gem_bo_map__wc` as
  `(wchar_t, char)` -- are well-formed v2 encodings of well-formed parameter lists, so no
  plausibility rule separates them from a real pre-Itanium symbol. That is why binutils
  2.42 no longer offers `gnu-v2` in `--format` at all; it is recorded under heading 0 of
  ROADMAP.md and in issue #6 rather than guessed at.

- **A `<template-param>` recorded as a substitution candidate was frozen to the wrong
  argument**, and so was anything built over one. ABI 5.1.10 makes a `<template-param>` a
  candidate in its own right, and the entry it contributes is *the parameter* -- `T_`,
  `T0_` -- not whatever argument was bound to it at the point the entry was made. The two
  differ whenever the back-reference is read under a different template scope, which is
  routine: a name mentioning a local entity writes the enclosing function's signature
  against *that* function's parameters, so a `T_` inside it enters the table, and a later
  `S<n>_` naming that entry belongs to the outer template. The mangler does this because
  it canonicalises a template type parameter by level and index, so `T_` of one template
  and `T_` of another are one node to it and the entry is reused.

  Freezing it produced a type the source disproves, spelled plausibly enough to pass for
  the real one: `std::__insertion_sort<llvm::cfg::Update<llvm::BasicBlock*>*, C>` came out
  taking `llvm::BasicBlock*`, and a generic lambda's `operator()<int>` came out taking
  `auto`. A recorded parameter is now a `ParameterReference`, resolved where the
  back-reference is read; a component built over one is a `DeferredProduction`, kept as
  its input span and read again under the scope in force, because a handle is
  already-built output and there is nothing in it to re-resolve. Re-reading is memoised on
  the entry and the scope -- but not inside a pack expansion, which reads its pattern once
  per member without the scope changing, and where a scope-keyed memo handed every member
  the first one's answer.

  Settled against the manglers, because the two references disagree and one of them is
  wrong. Over the 217,730 distinct Itanium symbols in every shared library a stock Ubuntu
  24.04 ships this changes the answer for **315** names. `llvm-cxxfilt` 18.1.3 differs
  from the corrected answer on 322 of them. GNU `c++filt` 2.42 refuses 227 and reads 95,
  agreeing with the corrected answer on 91; of the four left, three are the
  `std::once_flag::_Prepare_execution` constructor shape, where libstdc++'s own header
  settles it against *both* references, and one is a generic lambda whose own parameter
  reaches it through a substitution, where GNU is right and this is not -- one shipped
  symbol, described under heading 0 of ROADMAP.md.

  Five reduced sources are checked in under `tools/corpus_sources/reference_defects/`,
  compiled with g++ 13.3.0 and clang++ 18.1.3, and the names they emit are pinned
  alongside four shipped symbols in `tests/conformance/itanium-reference-defects.txt` --
  the one corpus here whose expected column comes from the declaration rather than from a
  demangler. `tools/generate_corpus.py` reads that file and excludes those names, so a
  regeneration cannot quietly record a reference's wrong answer again, and
  `tests/test_architecture.py` checks that the excused-name lists in the tool and in the
  suite still say the same thing.

  Consequences for the recorded numbers, all in the direction the evidence points. Four
  names left corpora recorded from llvm-cxxfilt for the new one -- three from the
  regression corpus, taking it to **28 / 28**, and one from the purpose-built llvm-style
  corpus, taking it to **279 / 279**. The gnu-style corpus rises to **299 / 300**, because
  one of the two pinned GNU divergences turned out to be ours rather than a disagreement
  between references. libcxxabi's own corpus goes *down*, 29,923 to **29,914 / 29,928**:
  it is llvm-cxxfilt's test file, so the nine vectors that record its model of this are a
  register of the defect rather than of ours, and they are named one by one in
  `tests/test_conformance.py`.

- **MSVC reported a bound the parse never had.** The parser narrows both of its bounds
  with ceilings of its own -- `min(limits.max_depth, MAX_DEPTH)` with `MAX_DEPTH` 64, and
  `min(limits.max_output, 8 * len(mangled) + 256)` -- and that is deliberate: a level
  there costs several interpreter frames, so capping it low is what stops CPython's own
  recursion limit from ever being the thing that ends a parse. A caller may tighten,
  never widen.

  The *report* read the caller's figure back out of `limits`, so a parse that stopped at
  64 announced `exceeded recursion depth limit of 200000` -- a number never in force,
  naming a limit already far above the ceiling that would change nothing if raised.
  Exactly the confusion the internal `_LimitHit` exists to prevent: a tool deciding
  whether to widen its `Limits` was told to widen something that is not the constraint.
  The bound that fired is now the bound reported.

- **`signature()` did not canonicalise the language.** The scheme was whatever the caller
  wrote, so a documented alias missed the separator table and skipped the scheme-specific
  extraction: `signature("+[A_B andThen:do:]", language="objective-c")` reported the whole
  spelling as `base_name` with `is_function` False, where `language="objc"` reported
  `andThen:do:` in `A_B`. Resolved through the registry now, as `parse()` already did.

- **JNI had no separator.** Its spelling joins with `.`, `jni` was absent from the table,
  and the `::` fallback made `com.example.Foo.bar` one base name with an empty namespace
  -- nothing said, for a scheme that is a path and nothing else.

- **A `Style` object was reduced to its name for the tree builder.** A style composed with
  `style(...)` keeps the base's name, so it was silently served the registered style's
  builder; and one whose name is not registered made `parse()` raise `unknown style` from
  inside the parser, for an object `demangle()` accepted. The builder is held by name only
  when the name really is that style's; otherwise it holds the object. The common path --
  `parse(name)`, whose style is the string `"llvm"` -- is unchanged.

- **An Objective-C method name was two tokens.** `+[Alpha copy_it:]` is a class and a
  selector with a space between them, and the stream filter's token pattern is a run of
  word characters, so it came apart into `+[Alpha` and `copy_it:]`. The bracketed form has
  an alternative of its own now.

  This fixes the tokenising, not the finding: a method reaches `find_symbols` from a
  symbol table in its *mangled* form -- `_i_Alpha319_copy_it_`, which holds no space, no
  bracket and no `+`/`-` -- and that has always been found. The bracketed form is what the
  mangled one demangles *to*, so it spells itself and is declined either way. What was
  wrong was one name being read as two.
- **A test suite that could not be collected on Windows.** Which is the platform this
  release's MSVC work needed a machine of, so it had to go.
  `TestBoundsAreEnforcedWhileWorking` built its pytest ids out of the hostile names
  themselves, one of which is sixty thousand characters: pytest puts the id in
  `PYTEST_CURRENT_TEST`, Windows refuses an environment variable past 32,767 characters,
  and the whole class errored at collection -- including the two cases about MSVC. The
  names now carry short labels as their ids, which they already had as a parameter. With
  that and the `requires_gnu_cxxfilt` guard put back in `d751c4d`, the suite is green on
  Windows.

- **MSVC: `demangle_type()` took a style and ignored it.** Every `MsvcOptions` field was
  inert on the bare-type entry point -- the one `UnDecorateSymbolName`'s
  `UNDNAME_TYPE_ONLY` corresponds to -- however the caller composed the style, because
  `parse_type` accepted an options object and passed neither the parser nor the renderer a
  copy of it. `demangle_type("PEAUS@@", language="msvc")` under `tag_kind=False` now spells
  `S *` rather than `struct S *`. Both had to be threaded, not just the renderer: this
  scheme resolves a back-reference against rendered text, so a template argument is spelled
  as it is read.

- **MSVC: three findings from asking `dbghelp` about the flags `llvm-undname` also has.**
  Recorded rather than resolved, because neither reference is wrong -- they answer a
  question the flags themselves do not settle, which is how far a flag reaches.
  `--no-calling-convention` and `--no-return-type` reach into a function type written as a
  template argument and `UnDecorateSymbolName` does not (41 names each);
  `UNDNAME_NO_ACCESS_SPECIFIERS` reaches into the symbol a local name is scoped by and
  `--no-access-specifier` does not (9 names); and `--no-member-type` groups `extern "C" `
  with `static` and `virtual` while `UNDNAME_NO_MEMBER_TYPE` keeps it (1 name). This
  library follows `llvm-undname` throughout, which is what those five are scored against.
  `UNDNAME_REACH_DIVERGENCES` in `tests/test_conformance.py` names one of each, so a
  future change to any of them is a deliberate edit.

- **Template parameters are tracked per level, as the reference tracks them.**
  `TL<k>_<n>_` names a parameter of an *enclosing* template, and the table behind it is
  a stack: level 0 is the innermost `<template-args>`, and each generic lambda and each
  template template parameter declaration opens a level of its own. Held flat, the
  levels overwrote each other and such a reference came out as the numbering it carried
  -- `T`, `T1` -- which names nothing at all. A lambda that *is* the entity being named
  starts from an empty stack; one written inside a type or an expression stacks on what
  is already in scope, which is what lets `T_` and `TL0__` mean different things in one
  signature.

  A level that is not in scope at all is now refused rather than named, as
  `llvm-cxxfilt` refuses it. Inside a `<constraint-expression>` it is still spelled by
  its own mangled text -- `C<T> && C<TL0_>` -- which is what the reference does there
  and for the reason it gives: not every enclosing template is tracked well enough
  inside a constraint to substitute reliably.

- **An expansion over an empty pack now disappears inside an expression too.** `Dp`
  already dropped the argument in a type list; `sp` kept it, so
  `getT<$_5>()()(std::forward<>(fp))` was printed where the reference prints
  `getT<$_5>()()()`. Fixed where the reference fixes it: a member of a comma-separated
  list that prints nothing takes its comma with it, which is one rule covering calls,
  braced lists, placement arguments and a `requires` parameter list alike. Tested by
  size rather than by rendering each member -- rendering made the structured benchmark
  1.4x slower on its own.

- **`sr` accepts template arguments after its type, and no qualifier levels after
  those.** `srN <unresolved-type> <template-args> E <base-unresolved-name>`, which
  Clang emits and the ABI's own grammar does not admit: it writes the arguments inside
  `<unresolved-type>` and requires at least one qualifier level. The arguments also sit
  *outside* the substitution entry the type records, so an `S_` written after one names
  the bare parameter -- recording the templated form instead left later references
  short.

  With these three, libcxxabi's own corpus goes from **29,918 to 29,923 of 29,928**.
  Four of the five left are bare `<type>` manglings refused as symbols on purpose and
  read by `demangle_type()`; the fifth is a self-referential conversion operator that
  neither demangler can spell as a declaration.

- **A vector type was spelled LLVM's way under the GNU style.** `Dv4_i` came out
  `int vector[4]` for both styles; `c++filt` writes `int __vector(4)`, which is how GCC's
  own diagnostics spell it. SIMD code mangles `Dv` constantly, so this was not an obscure
  corner. Carried by a new `gnu_vector_spelling` option, as the other divergences are.

- **An array bound was always spaced off its element type.** `A3_Dv4_i` came out
  `int vector[4] [3]` where `llvm-cxxfilt` prints `int vector[4][3]`: the reference omits
  the space whenever what it last printed already ended in a bracket, and only the
  multi-dimensional case of that rule was implemented. What comes before the bound moves
  as declarators nest -- a `const` or a `*` goes in between -- so the decision is re-made
  by every constructor that changes the left half, which is what gets
  `int vector[4] const [3]` and `int vector[4] (*) [3]` right as well.

- **`demangle_type` no longer invents `auto` for a template parameter.** In a whole
  symbol an unresolved `T_` is spelled `auto`, which is what both references do and what
  generic lambdas depend on -- a return type is encoded ahead of the arguments that bind
  it. A bare type has no enclosing template and can never acquire one, so there `auto`
  would name a type that is not in the encoding; `c++filt -t` refuses these and this now
  does too.

- **Delphi: a `%` (or `$`) where a type was expected hung the parser.** `copy_type`
  treated those terminator letters as a no-op and did not advance, so `copy_args` called
  it forever on names such as `@foo$q%`. They are now refused as an unknown type.
  `Limits.max_depth` and `Limits.max_substitutions` are counted through `copy_type` /
  `copy_name` and the argument back-reference table, raising `LimitExceeded` like the
  other schemes. A function-pointer parameter (`double (*)(float, int)`) is one tree
  child; splitting the spelling on every `", "` had made it two.

- **Two Itanium gaps, found by checking against the references over whole shipped
  libraries rather than over the recorded sample.** The library now agrees with
  `llvm-cxxfilt` on all 264,610 readable C++ symbols in libLLVM, libclang-cpp and
  libstdc++, where it previously missed two.

  `TC` -- the construction vtable, `TC <type> <offset> _ <base type>`, spelled
  `construction vtable for <base>-in-<derived>` -- was simply not implemented, so every
  one in the shipped libstdc++ and libclang-cpp was refused.

  And a `Dp` expansion whose pattern ranges over an *empty* pack was printing one
  argument where it should print none: `std::async` came out with a spurious
  `std::decay<>::type...` in its return type. An expansion has one copy per member of
  the pack it ranges over, so an empty pack means no copies -- and there is no other way
  to tell, because the pattern spells perfectly well on its own and only the emptiness
  of the pack says there are none of it.

- **`parse(name).spell()` reported a stack overflow as `RecursionError`.** `max_depth`
  bounds the parse; rendering the tree afterwards is a second walk with frames of its
  own, so a tree well inside the limit could still be deeper than the interpreter's
  stack. The documented contract is that these entry points raise `DemanglingError` and
  nothing else, so it now comes back as `LimitExceeded`. `walk()` no longer recurses at
  all, so `find()` works on a tree too deep to render. Found by an adversarial
  differential over a million inputs; it was there before this release's performance
  work and is not caused by it.

- **A Rust symbol carrying a literal non-ASCII character is refused, as the reference
  refuses it.** Both manglings are checked for it, and the check was written as a
  per-character `ord(c) & 0x80` test -- which is not the rule. The reference reads the
  symbol as *bytes*, so U+0100 fails it as two bytes that both have bit 7 set, while as
  one character its value has bit 7 clear and it passed here: `_RC1\u0100` came out as
  `\u0100` where `rustc-demangle` echoes it back unread. Neither mangling ever carries a
  non-ASCII character literally -- v0 spells one in punycode, the legacy scheme writes
  `$u0100$` -- so a name that does is not a Rust symbol. Measured over 8,000 symbols with
  a non-ASCII character spliced in: agreement with the reference goes from 5,954 to
  7,932, and nothing that agreed before disagrees now.

- **Substitution numbering for a template template parameter application.** A
  `<template-param>` used as the base of a template application was not recorded as a
  substitution candidate in its own right, so every later back-reference in such a name
  was one short. `templateTemplate<outer::inner::Holder, int>(int)` came out as
  `(outer::inner::Holder<int, 3>)`, and the name g++ and clang++ actually emit for the
  same declaration was refused outright.

  The behaviour had been settled by probing `llvm-cxxfilt` 18, which is wrong here --
  LLVM changed its own answer between 18 and 20. It is settled now against the manglers:
  g++ 13.3 and clang++ 18.1.3 both emit `S5_` for the parameter, which is only reachable
  if the parameter took an index of its own. One of the three pinned GNU divergences is
  resolved by the fix, and the corpus expectation that had recorded LLVM 18's answer is
  corrected.

- **Every scheme now enforces `Limits` the same way, and enforces it while building.**
  Bounds that were checked after a string had been assembled cannot stop the assembly:
  the Rust printer, the Swift image loaders and punycode decoder, the D printer and the
  Delphi parser all bound their output as they write it now. A nested `Dp` pack expansion
  in an Itanium name cost the product of the arities -- 61 bytes took 3.3 seconds, and
  grew exponentially -- and is charged for the type productions it actually performs.

- **Three ways of answering with something the symbol does not say**, all removed: a
  Rust name that demangled to the empty string, a Rust parse that consumed only a prefix
  of the input and reported the rest as read, and the Itanium `on` operator inventing a
  type it had not been given.

- **A thread-unsafe Rust parser and a cubic Objective-C search.** The Rust demangler kept
  parser state on a module-level object; the Objective-C GNU-family reader enumerated its
  readings in O(n^3).

- **The result cache is keyed on what changes the answer**, so a style registered after a
  name was demangled cannot be served the older spelling.

- **Running out of stack is reported as the bound it is** rather than as `RecursionError`,
  which the documented contract says cannot escape.

- **Itanium spelling**: exception specifications, cv-qualifier order, abi tags, bracket
  placement, a lambda's own parameters, `auto`, conversion types and pack patterns read
  where they belong, and only a declaration's own name suppressing its return type.

- **GNU style now reproduces `c++filt`'s angle spacing** and its C99 complex spelling,
  and brackets a callee only where `c++filt` does. Over the 44,049 C++ symbols in the
  shipped libLLVM the two now differ on 31, and on every one of those this matches
  `llvm-cxxfilt` exactly.

- **D**: every construct libiberty's own corpus exercises, and its output bounded while
  it is built. The spellings that closed the last 73 have no counterpart in the D ABI and
  were derived by running `c++filt --format=dlang` over the input space: the five
  characters it names inside a string (`\a` and `\b` are not among them, and neither `"`
  nor a backslash is escaped at all), the different rule for a character literal, hex
  float and complex values, associative-array values written as pairs where the type says
  so -- through a back reference, if that is how the type was written -- struct and
  function-literal values, `extern(Pascal)`, the anonymous and `__S<n>` path components it
  leaves out, and the malformed template instances it refuses rather than printing back.

### Conformance

Measured against the reference projects' *own* corpora, all pinned in both directions so
a number can only go up and cannot quietly stop being accurate.

- **Itanium**, libcxxabi's `DemangleTestCases.inc`: 29,728 to **29,918 of 29,928**.
- **Swift**, `test/Demangle/Inputs/manglings.txt`: 457 to **513 of 513**, with no name
  answered by a *different* spelling at any point along the way.
- **Rust**, rustc-demangle's own vectors: 38 to **47 of 51**.
- **D**, libiberty's `d-demangle-expected`: 293 to **366 of 366**.
- Four productions taken from libcxxabi's own parser rather than from the ABI document,
  which describes none of them the way the reference reads them: a block written in a
  C++ function (`___Z3foov_block_invoke`, which the Objective-C scheme had been claiming
  and spelling without reading the enclosing name); a vendor qualifier and the
  cv-qualifiers under it as *one* substitutable component, so `S0_` in
  `_Z1fPU3AS1KiS0_` names the pointer and the second parameter keeps it; a vendor
  qualifier written after the whole declarator, `void () block_pointer`; a built-in
  abbreviation carrying ABI tags becoming substitutable where the bare abbreviation is
  not; and a lambda written as a template argument, `X<[](){...}>`.

- **GNU style** against `c++filt` 2.42 over libLLVM's 44,049 C++ symbols: 1,419
  differences to **31**, and from there -- see Added, above -- to **none**: every name
  `c++filt` reads in that library now comes back byte for byte as it spells it. A
  further 97 names it refuses outright and this reads.

### Changed

- **Python 3.13 is the floor, and the test matrix is no longer a cross product.**
  `requires-python` was `>=3.11`; three operating systems by four versions was twelve
  test rows, plus a PyPy one, for a library whose only platform-dependent surface is the
  harness around it. Both supported versions run on Linux now, with one row each on
  macOS and Windows -- the ceiling and the floor, so neither end of the range is only
  ever exercised on Linux. Fourteen rows to five.

  The PyPy row goes with the floor rather than by choice: PyPy's newest is Python 3.11,
  so there is no PyPy this package installs on, and the classifier claiming otherwise
  would have been a promise nothing runs. `ruff` targets `py313` and `ty` assumes it.

- **MSVC: a suppressed calling convention now takes its space with it.** `int ( *)()` is
  a convention the mangling spells with nothing, and the reference keeps the space it
  would have filled; `int (*)(void)` is one that was suppressed. The two were spelled
  alike before, because until now nothing could suppress a convention in that position.
  Reachable only with `ms_keywords=False`, so no spelling anything already asked for
  changes.

- `demangle()` output is unchanged for every symbol. This was checked against a snapshot
  taken before the work started, not asserted.

## [0.1.0] - 2026-08-25

First extraction of the demanglers developed inside
[SMDA](https://github.com/danielplohmann/smda) into a standalone library, rebuilt around
a scheme-agnostic core.

### Added

- **Itanium C++ ABI** demangler, written from the specification. Parses to a structured
  tree.
- **MSVC** decorated-name demangler, also structured, with its own node kinds and
  renderer because its declarator spelling genuinely differs from the C-family one.
- **Rust** legacy (`_ZN`) and v0 (`_R`) demangling, including punycode identifiers and
  v0 structural const arguments.
- **Symbol-table decorations** -- ELF version suffixes and compiler clone suffixes --
  handled as structure rather than as each grammar's problem.

### Conformance

Every checked-in corpus is exact against its reference, and so are whole symbol tables
read from shipped binaries -- about 112,000 real symbols:

| Source | Reference | Exact |
|---|---|---|
| `libLLVM.so.18.1` | `llvm-cxxfilt` 18.1.3 | 44,186 / 44,186 |
| `libclang-cpp.so` + Polly + LTO | `llvm-cxxfilt` 18.1.3 | 41,140 / 41,140 |
| Rust toolchain | `rustc-demangle` 0.1.28 | 20,697 / 20,697 |
| `libstdc++.so.6` | `llvm-cxxfilt` 18.1.3 | 5,913 / 5,913 |
| Rust, both schemes | `rustc-demangle` 0.1.28 | 5,316 / 5,316 |
| MSVC (LLVM's own corpus) | `llvm-undname` 18.1.3 | 609 / 609 |
| Purpose-built C++ | `llvm-cxxfilt` 18.1.3 | 278 / 278 |

The three GNU-style shortfalls are disagreements between the two references about
substitution table contents, pinned by name.
- A **builder protocol** so one parser serves both a fast text path and a structured AST
  path without a second implementation to keep in sync.
- **Plugin registry** with `demangle.languages` entry-point discovery, so a separate
  distribution can add a scheme without patching this one.
- **Output styles** (`llvm`, `gnu`) for the places where the reference implementations
  legitimately disagree.
- `demangle` command-line tool.
- Conformance, property-based, fuzz, robustness and architecture-boundary test suites;
  reproducible benchmarks with a regression gate that also fails when a benchmark gets
  faster by doing less work.
- API reference published from docstrings at <https://r0ny123.github.io/demangle/>.

[Unreleased]: https://github.com/r0ny123/demangle/compare/v0.9.10...HEAD
[0.9.10]: https://github.com/r0ny123/demangle/compare/v0.9.9...v0.9.10
[0.9.9]: https://github.com/r0ny123/demangle/compare/v0.9.8...v0.9.9
[0.9.8]: https://github.com/r0ny123/demangle/compare/v0.9.7...v0.9.8
[0.9.7]: https://github.com/r0ny123/demangle/compare/v0.9.6...v0.9.7
[0.9.6]: https://github.com/r0ny123/demangle/compare/v0.9.5...v0.9.6
[0.9.5]: https://github.com/r0ny123/demangle/compare/v0.9.4...v0.9.5
[0.9.4]: https://github.com/r0ny123/demangle/compare/v0.9.3...v0.9.4
[0.9.3]: https://github.com/r0ny123/demangle/compare/v0.9.2...v0.9.3
[0.9.2]: https://github.com/r0ny123/demangle/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/r0ny123/demangle/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/r0ny123/demangle/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/r0ny123/demangle/compare/v0.7.1...v0.8.0
[0.7.1]: https://github.com/r0ny123/demangle/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/r0ny123/demangle/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/r0ny123/demangle/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/r0ny123/demangle/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/r0ny123/demangle/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/r0ny123/demangle/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/r0ny123/demangle/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/r0ny123/demangle/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/r0ny123/demangle/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/r0ny123/demangle/releases/tag/v0.1.0
