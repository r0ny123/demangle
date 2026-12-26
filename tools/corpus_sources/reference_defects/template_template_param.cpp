// A template template parameter applied to arguments contributes *two* substitution
// entries: the parameter, which 5.1.10 names as a candidate in its own right, and the
// specialisation built over it, which is a <type>. `llvm-cxxfilt` 18 records only the
// second, so every back reference at or after that index is one entry out.
//
// `f` is the shape where the shift runs off the end and the reference refuses the name
// outright; `g` is the shape where it lands one short and answers `char<int>`, which is
// not a type.
//
// In front of a `::` it's the other way round, and it records only the parameter: `h`
// and `k` are the same two shapes there. g++ writes an ordinary template it has already
// used in the same way, which is `m`; clang spells the name out again and enters nothing.

template <class T>
struct A {
  T v;
};

template <template <class> class C, class T>
void f(C<T>, C<T>, C<T>) {}

template <template <class> class C, class T>
void g(C<T>, C<int>) {}

template <class T>
struct B {};

template <int N>
struct Num {};

template <class T>
struct Is {
  static constexpr int value = 1;
};

template <template <class> class C, class T>
void h(Num<C<T>::value>, A<T>, A<T> *) {}

template <template <class> class C, class T>
void k(Num<C<T>::value>, C<T> *, T) {}

template <class T>
void m(Num<Is<T>::value && !Is<A<T>>::value>, B<T>, B<T> *) {}

void use() {
  f(A<int>{}, A<int>{}, A<int>{});
  g(A<char>{}, A<int>{});
  h<Is, int>({}, {}, nullptr);
  k<Is, int>({}, nullptr, 0);
  m<int>({}, {}, nullptr);
}
