"""The demangling tree Swift's own demangler builds.

A Swift symbol is not read into a string. The compiler's demangler builds a tree of
`Node`s, each with a kind, optionally a text or an index, and children; a separate printer
walks that tree to produce the spelling. Two things force this shape:

* The mangling is **postfix**. `demangleOperator` pushes onto a stack and operators pop
  their operands back off, so an operand is read long before the thing that consumes it.
  There is no point at which a string could be accumulated left to right.
* The printer's decisions depend on *context* -- whether a type is a function's result,
  whether a class is being named as a type or as a declaration's parent -- which is not
  available where the type is read.

The kind names are the compiler's own, transcribed from `DemangleNodes.def`, and the kind
sets below come from the same file: `CONTEXT_NODE` marks the kinds that can be a
parent for a nested declaration, which is what `popContext` looks for.
"""

__all__ = [
    "ANY_GENERIC_KINDS",
    "CONTEXT_KINDS",
    "DECL_NAME_KINDS",
    "ENTITY_KINDS",
    "FUNCTION_ATTR_KINDS",
    "REQUIREMENT_KINDS",
    "Node",
]

CONTEXT_KINDS = frozenset(
    [
        "Allocator",
        "AnonymousContext",
        "AutoDiffFunction",
        "BorrowAccessor",
        "Class",
        "Constructor",
        "Deallocator",
        "DefaultArgumentInitializer",
        "Destructor",
        "DidSet",
        "Enum",
        "ExplicitClosure",
        "Extension",
        "Function",
        "Getter",
        "GlobalGetter",
        "IVarDestroyer",
        "IVarInitializer",
        "ImplicitClosure",
        "InitAccessor",
        "Initializer",
        "IsolatedDeallocator",
        "MaterializeForSet",
        "ModifyAccessor",
        "Module",
        "MutateAccessor",
        "NativeOwningAddressor",
        "NativeOwningMutableAddressor",
        "NativePinningAddressor",
        "NativePinningMutableAddressor",
        "OpaqueReturnTypeOf",
        "OtherNominalType",
        "OwningAddressor",
        "OwningMutableAddressor",
        "PropertyWrappedFieldInitAccessor",
        "PropertyWrapperBackingInitializer",
        "PropertyWrapperInitFromProjectedValue",
        "Protocol",
        "ProtocolSymbolicReference",
        "ReadAccessor",
        "Setter",
        "Static",
        "Structure",
        "Subscript",
        "TypeAlias",
        "TypeSymbolicReference",
        "UnsafeAddressor",
        "UnsafeMutableAddressor",
        "Variable",
        "WillSet",
        "YieldingBorrowAccessor",
        "YieldingMutateAccessor",
    ]
)

#: Attributes that wrap a whole symbol; popped off the stack before anything else.
FUNCTION_ATTR_KINDS = frozenset(
    [
        "FunctionSignatureSpecialization",
        "GenericSpecialization",
        "GenericSpecializationPrespecialized",
        "InlinedGenericFunction",
        "GenericSpecializationNotReAbstracted",
        "GenericPartialSpecialization",
        "GenericPartialSpecializationNotReAbstracted",
        "GenericSpecializationInResilienceDomain",
        "ObjCAttribute",
        "NonObjCAttribute",
        "DynamicAttribute",
        "DirectMethodReferenceAttribute",
        "VTableAttribute",
        "PartialApplyForwarder",
        "PartialApplyObjCForwarder",
        "OutlinedVariable",
        "OutlinedReadOnlyObject",
        "OutlinedBridgedMethod",
        "MergedFunction",
        "DistributedThunk",
        "DistributedAccessor",
        "DynamicallyReplaceableFunctionImpl",
        "DynamicallyReplaceableFunctionKey",
        "DynamicallyReplaceableFunctionVar",
        "AsyncFunctionPointer",
        "AsyncAwaitResumePartialFunction",
        "AsyncSuspendResumePartialFunction",
        "AccessibleFunctionRecord",
        "BackDeploymentThunk",
        "BackDeploymentFallback",
        "BackDeploymentTypeMetadataAccessor",
        "HasSymbolQuery",
        "CoroFunctionPointer",
        "DefaultOverride",
    ]
)

#: `isDeclName`.
DECL_NAME_KINDS = frozenset(
    [
        "Identifier",
        "LocalDeclName",
        "PrivateDeclName",
        "RelatedEntityDeclName",
        "PrefixOperator",
        "PostfixOperator",
        "InfixOperator",
        "TypeSymbolicReference",
        "ProtocolSymbolicReference",
    ]
)

#: `isAnyGeneric`.
ANY_GENERIC_KINDS = frozenset(
    [
        "Structure",
        "Class",
        "Enum",
        "Protocol",
        "ProtocolSymbolicReference",
        "OtherNominalType",
        "TypeAlias",
        "TypeSymbolicReference",
        "BuiltinTupleType",
    ]
)

#: `isRequirement`.
REQUIREMENT_KINDS = frozenset(
    [
        "DependentGenericParamPackMarker",
        "DependentGenericParamValueMarker",
        "DependentGenericSameTypeRequirement",
        "DependentGenericSameShapeRequirement",
        "DependentGenericLayoutRequirement",
        "DependentGenericConformanceRequirement",
        "DependentGenericInverseConformanceRequirement",
    ]
)

#: `isContext` also answers yes for `BuiltinTupleType`, which is not a `CONTEXT_NODE`.
#: The set above is every `CONTEXT_NODE` in `DemangleNodes.def` at the revision
#: `tools/swift-demangle-reference/` builds; `tests/test_swift.py` pins the count.
CONTEXT_KINDS = CONTEXT_KINDS | {"BuiltinTupleType"}


#: `isEntity`. Deliberately loose, as in the reference: some kinds it accepts are not
#: entities.
ENTITY_KINDS = CONTEXT_KINDS | {"Type"}


class Node:
    """One node of the demangling tree.

    A node carries *either* text or an index, never both -- the reference has separate
    payload slots and asserts on the wrong one -- so the two are kept apart here as well
    rather than collapsed into one `value` that a caller would have to interpret.
    """

    __slots__ = ("children", "index", "kind", "text")

    def __init__(self, kind, text=None, index=None, children=None):
        self.kind = kind
        self.text = text
        self.index = index
        self.children = children if children is not None else []

    @property
    def first(self):
        return self.children[0]

    def child(self, at):
        return self.children[at]

    def add(self, child):
        self.children.append(child)
        return self

    def __len__(self):
        return len(self.children)

    def __iter__(self):
        return iter(self.children)

    def __repr__(self):
        payload = ""
        if self.text is not None:
            payload = f" {self.text!r}"
        elif self.index is not None:
            payload = f" #{self.index}"
        return f"<{self.kind}{payload} {len(self.children)} children>"
