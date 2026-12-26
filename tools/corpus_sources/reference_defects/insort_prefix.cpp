// The same defect as insort_composite.cpp, for a class that so far has only been named in
// front of another: `Update<I>` enters the table as the prefix of `Update<I>::Node`, and
// `insort`'s second parameter is a back-reference to that. With `I = nn::BB**` it is
// `nn::Update<nn::BB**>*`; llvm-cxxfilt 18 prints `nn::Update<nn::BB*>*`, and GNU c++filt
// 2.42 prints what the declaration says.
namespace nn {
struct BB;

template <class T>
struct Update {
    struct Node {};
};

template <class I, class C>
void insort(typename Update<I>::Node n, Update<I>* p, C c) {}

template <class T>
void legalize(typename Update<T>::Node n) {
    auto cmp = [] {};
    insort<T*, decltype(cmp)>({}, nullptr, cmp);
}

template void legalize<BB*>(Update<BB*>::Node);
}  // namespace nn
