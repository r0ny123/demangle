// clang++ -target arm64-apple-macos13 -fobjc-arc -c arc_blocks.mm
//
// ARC qualifies the block of a template argument, `__strong` unless it says otherwise.
// Clang enters the block in the substitution table and then the qualified block.

template <typename T> struct Box {};
template <typename T, typename U> struct Two {};

typedef void (^Block)(int);

void b1(Two<Block, Box<Block>>) {}
void b2(Box<__weak Block>, Box<Block>, Block) {}
template <typename T> void b3(T, void (^)(T), Box<T> *) {}
template void b3<Block>(Block, void (^)(Block), Box<Block> *);
