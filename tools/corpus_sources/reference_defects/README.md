# Sources for `tests/conformance/itanium-reference-defects.txt`

A corpus is normally the reference demangler's own output, recorded next to the name
(`tools/generate_corpus.py`). These names cannot be recorded that way, because on each
of them the reference's answer is not the right one. Most are a reference resolving a
`<template-param>` recorded in the substitution table to the argument bound to it where
the entry was made, rather than where the back-reference is read; the two differ
whenever the entry was made inside a local entity's enclosing signature. The rest are
other reference defects -- a mis-printed expression, a miscounted substitution
candidate -- and two places where the compilers themselves disagree with each other or
with the ABI. The table says which each source is.

So the expected column here is derived from the **declaration**, not from a demangler.
Each source below is compiled with the compiler named in the corpus, the emitted symbol
is read out of the object file with `nm`, and the spelling is what the source says that
symbol's type is. That is the only ground truth a demangler has.

This directory is deliberately *not* swept by `tools/generate_corpus.py`, which globs
`corpus_sources/*.cpp` and would record the reference's wrong answer.

| source | compiler | what each reference does |
| --- | --- | --- |
| `insort.cpp` | g++ 13.3.0 | llvm-cxxfilt 18 wrong; GNU c++filt 2.42 correct |
| `insort_composite.cpp` | g++ 13.3.0 | the same, for a composite built over the parameter |
| `insort_prefix.cpp` | g++ 13.3.0 and clang++ 18.1.3, identically | the same, for a class named in front of a nested one |
| `generic_lambda.cpp` | g++ 13.3.0 | llvm-cxxfilt 18 wrong; GNU c++filt 2.42 correct |
| `member_template_lambda.cpp` | g++ 13.3.0 and clang++ 18.1.3, identically | the same defect the other way round: the closure's own `auto` written as the enclosing template's `T_` entry; llvm-cxxfilt 18 wrong, GNU c++filt 2.42 correct |
| `prepare_execution.cpp` | g++ 13.3.0 | both references wrong |
| `auto_marshall.cpp` | clang++ 18.1.3 | llvm-cxxfilt 18 wrong; GNU c++filt 2.42 refuses |
| `value_init_new.cpp` | g++ 13.3.0 and clang++ 18.1.3, identically | a different defect: llvm-cxxfilt 18 and 20 print `new T()` as `new T`, the expression that does not value-initialise; GNU c++filt 2.42 correct |
| `division.cpp` | g++ 13.3.0 and clang++ 18.1.3, identically | a printing defect: llvm-cxxfilt 18 and 20 give `/` the precedence of an assignment, so `(sizeof(T) + 1) / 2` prints as `sizeof (int) + 1 / 2`; GNU c++filt 2.42 correct |
| `template_template_param.cpp` | g++ 13.3.0 and clang++ 18.1.3, identically but for `m` | a different defect, about the *count* of entries: `<template-template-param> <template-args>` is two candidates by 5.1.10 and llvm-cxxfilt 18 records only the second, so it refuses one of these names and answers `char<int>` for the other; in front of a `::` it records only the first; GNU c++filt 2.42 correct |
| `inheriting_constructor.cpp` | g++ 13.3.0 and clang++ 18.1.3, each under its own rule | a compiler split rather than a demangler defect: g++ enters an inheriting constructor's `<base class type>` in the substitution table and clang does not, so each writes a numbering the other cannot read. llvm-cxxfilt 18 implements clang's and refuses g++'s; GNU c++filt 2.42 reads both parameter lists and names the constructor `D::C`. For a constructor template g++ enters the constructor as well, which llvm-cxxfilt 18 does under either |
| `class_in_its_constraints.cpp` | clang++ 18.1.3 | a count defect: clang enters a class template twice where a constraint inside it names it, once as `Box<T>` and once as what `Box` means there; llvm-cxxfilt 18 and GNU c++filt 2.42 refuse the names, and LLVM 21 reads the constructor's last `U *` as `T *`. g++ 14 enters it once |
| `closure_prefix.cpp` | g++ 13.3.0 under `-fabi-version=17`, GCC 12's default | a numbering defect in the *compiler*, which every demangler then reads by the ABI's rule: GCC 12 and earlier left the prefix before a lambda's `M` out of the substitution table, so every later `S<n>_` is one lower than the ABI says. llvm-cxxfilt 18, LLVM main and GNU c++filt 2.42 all print `ns::Box`, a template with no arguments, as a parameter type; see `ItaniumOptions.closure_prefix_substitution` |
| `objc_protocol_builtin.mm` | clang++ 18.1.3, `-target arm64-apple-macos13 -fobjc-arc` | a count defect: under protocols and `__kindof` clang writes `id` and `Class` as builtins, which enter no substitution, but both references enter one for them; llvm-cxxfilt 18 and 21 and GNU c++filt 2.42 all misread every later back-reference |
| `arc_blocks.mm` | clang++ 18.1.3, `-target arm64-apple-macos13 -fobjc-arc` | a count defect: clang enters a block and then the block ARC has qualified, and llvm-cxxfilt 18 and 21 only the second; GNU c++filt 2.42 correct |
| `calling_convention.cpp` | g++ 13.3.0 with `-m32` for `stdcall`, clang++ 18.1.3 for `swiftcall` | a count defect: a function type and its calling convention are one entry, and two to llvm-cxxfilt 18 and 21 and GNU c++filt 2.42 and 2.46, which also enter the `swift_context` of a parameter |
| `object_size.cpp` | clang++ 18.1.3 | both references give a parameter's `pass_object_size` to the next one, or refuse the name if there is none |
| `target_types.cpp` | g++ 14.2.0 for `powerpc64le-linux-gnu` with `-mabi=ieeelongdouble` and for `aarch64-linux-gnu` with `-march=armv9-a+sve2+bf16 -msve-vector-bits=512`, clang++ 20.1.2 for the latter with `+sme` | a count defect: the compilers enter neither `long double` nor `__bf16`, and a vector of a fixed length once; both references enter the types and the parts |

Rebuild a symbol with, for example:

```console
g++ -std=c++17 -c insort.cpp -o /tmp/insort.o && nm /tmp/insort.o | grep insortI
```
