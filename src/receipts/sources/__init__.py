"""Official data sources. Owned by Hudaifah.

Each file covers one kind of claim and has two plain functions:

    def plan(claim: Claim) -> list[Call]
    def read(claim: Claim, results: list[CallResult]) -> list[Evidence]

`plan` says which Produck routes to call. The engine calls them.
`read` turns the answers into evidence. Neither function touches the network.
"""
