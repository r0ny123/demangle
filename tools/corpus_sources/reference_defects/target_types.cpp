// Types of one target only, and what each adds to the substitution table. Compiled for
// PowerPC and for Arm; see the README for the commands.
struct A {};
template <class T> struct Box {};

#ifdef __powerpc64__

// `std::__floating_to_chars_hex<long double>` in libstdc++ has this shape.
struct Result {};
template <class T> Result to_chars(char *, char *, T) { return {}; }
template Result to_chars(char *, char *, long double);

void sum(long double const *, long double const *, A &, A &) {}

typedef __vector __bool int Mask;
void select(Mask, Mask, A &, A &) {}

#else

void bf(__bf16 const *, __bf16 const *, A &, A &) {}

typedef __SVInt32_t Fixed __attribute__((arm_sve_vector_bits(512)));
void vec(Fixed, Fixed *, Box<Fixed>, Fixed *) {}

#ifdef __clang__
void run(void (*)(A) __arm_streaming, A *, void (*)(A) __arm_streaming) {}
#endif

#endif
