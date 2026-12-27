// An inheriting constructor's `<base class type>` is a `<type>`, which 5.1.10 makes a
// substitution candidate -- and the two compilers disagree about whether to enter it.
//
// g++ 13.3.0 enters it and writes `_ZN1DCI21CENS0_4KindES1_`, whose `S0_` is that entry;
// clang++ 18.1.3 does not, and spells `C` again: `_ZN1DCI21CEN1C4KindES1_`, whose `S1_`
// is therefore one entry further along. Each name is unreadable under the other's rule.
//
// Both parameters below are `C::Kind`, which is what makes the disagreement visible: a
// reader that applies the wrong rule prints the second one as `C`.
//
// A constructor template makes it two entries. g++ enters the constructor as well, as the
// template its arguments go with; clang writes them as part of the constructor's name and
// enters nothing. So for `F` one writes `PS5_` where the other writes `PS3_`. For `E` the
// list comes straight after `Any`, which isn't a template, and only the `T_` in the
// signature says so.

struct C {
  struct Kind {
    int v;
  };
  C(Kind);
  C(Kind, Kind);
};

struct D : C {
  using C::C;
};

D one(C::Kind k) { return D(k); }
D two(C::Kind k) { return D(k, k); }

struct Late {};

struct Any {
  template <class U>
  Any(U, Late, Late, U *) {}
};

struct E : Any {
  using Any::Any;
};

namespace ns {
template <class T>
struct Box {
  template <class U, class V>
  Box(U, V, U *, V *) {}
};
}  // namespace ns

struct F : ns::Box<int> {
  using ns::Box<int>::Box;
};

E three(char c, Late l) { return E(c, l, l, &c); }
F four(char c, Late l) { return F(c, l, &c, &l); }
