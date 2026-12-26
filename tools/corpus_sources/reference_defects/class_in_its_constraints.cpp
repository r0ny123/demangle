// A class template that its own constraints name. Clang has two types for it there, the
// specialisation `Box<T>` and the one that `Box` alone names, and enters both the first
// time it writes the class. What comes after is counted from there, and refers to the
// second: the last parameter of the constructor is `S7_`, and that is `char *`, as the
// second one is.
//
// g++ 14 enters the class once. It leaves constraints out of a member's template
// arguments, so it only shows in the clause of `clear`, where it writes `PS4_` for clang's
// `PS5_`.

template <class T, class U>
concept Other = !__is_same(T, U);

namespace ns {
template <class T>
struct Box {
  template <Other<Box> U>
  Box(U, U *, T *, U *) {}

  void clear(T *)
    requires Other<T, Box> && Other<T, Box *>
  {}

  template <class U>
  struct In {
    template <Other<In> V>
    void set(V, V *, T *, V *) {}
  };
};
}  // namespace ns

void use() {
  char c;
  int i;
  ns::Box<int> box(c, &c, &i, &c);
  box.clear(&i);
  ns::Box<int>::In<short>{}.set(c, &c, &i, &c);
}
