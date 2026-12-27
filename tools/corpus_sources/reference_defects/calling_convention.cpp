// g++ -m32 -c calling_convention.cpp
// clang++ -c calling_convention.cpp
//
// A calling convention is part of the function type, so the two are one entry in the
// substitution table: in `c1`, the callback, a pointer to it, and `A *` are three. What
// Clang writes in front of a parameter, `swift_context`, is no entry of its own.

struct A {};
struct Context {};

#ifdef __i386__
#define CALLBACK __attribute__((stdcall))
#else
#define CALLBACK __attribute__((swiftcall))
#endif

typedef CALLBACK void Callback(A *);
void c1(Callback *, A *, Callback *) {}
void c2(CALLBACK int (A::*)(int) const, A *, CALLBACK int (A::*)(int) const) {}

#ifdef __clang__
typedef CALLBACK void Method(A *, __attribute__((swift_context)) Context *);
void c3(Method *, Context *, Method *, A *) {}
#endif
