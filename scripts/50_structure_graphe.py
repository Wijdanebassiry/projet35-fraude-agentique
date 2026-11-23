"""Structure du graphe PaySim : composantes connexes, PageRank et Louvain apportent-ils
quelque chose en plus du degré entrant ?
ATTENTION : ce script regarde le graphe COMPLET (y compris le futur). Il sert uniquement à
diagnostiquer la structure, jamais à fabriquer des features (ce serait une fuite).
Prérequis : pip install igraph   (scipy est déjà installé)
Usage : python scripts/50_structure_graphe.py"""
from pathlib import Path
import numpy as np
import pandas as pd
import igraph as ig
from scipy.stats import spearmanr

df = pd.read_parquet(Path("data/paysim_split.parquet"), columns=["nameOrig", "nameDest"])
codes, uniq = pd.factorize(pd.concat([df["nameOrig"], df["nameDest"]], ignore_index=True))
n = len(df)
orig, dest = codes[:n], codes[n:]
g = ig.Graph(n=len(uniq), edges=list(zip(orig.tolist(), dest.tolist())), directed=True)
print(f"noeuds : {g.vcount()} | arêtes : {g.ecount()}")

cc = g.connected_components(mode="weak")
sizes = np.array(cc.sizes())
print(f"composantes connexes : {len(sizes)} | plus grande : {sizes.max()} noeuds")
print(f"composantes de taille 2 : {(sizes == 2).sum()} | taille 3 : {(sizes == 3).sum()} | taille >= 4 : {(sizes >= 4).sum()}")

dest_nodes = np.unique(dest)
indeg = np.array(g.indegree())
pr = np.array(g.pagerank(directed=True))
print(f"Spearman PageRank vs degré entrant (destinataires) : {spearmanr(pr[dest_nodes], indeg[dest_nodes])[0]:.3f}")

lv = g.as_undirected(mode="collapse").community_multilevel()
member = np.array(lv.membership)
comm_sizes = np.bincount(member)
print(f"communautés Louvain : {len(comm_sizes)} | taille médiane : {int(np.median(comm_sizes))} | max : {int(comm_sizes.max())}")
print(f"Spearman taille de communauté vs degré entrant (destinataires) : "
      f"{spearmanr(comm_sizes[member[dest_nodes]], indeg[dest_nodes])[0]:.3f}")
print(f"Louvain = composantes connexes ? {len(comm_sizes) == len(sizes)}")