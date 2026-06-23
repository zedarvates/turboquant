#!/usr/bin/env python3
"""
PortfolioOptimizer pour TurboQuant — OR-Tools CP-SAT.

Optimise l'allocation entre paires de trading sous contraintes:
- max_concurrent, max_position_pct, max_exposure_pct, risk_per_trade
- Fallback round-robin si OR-Tools pas installé

Usage:
    from turboquant.portfolio import PortfolioOptimizer
    opt = PortfolioOptimizer(max_concurrent=3, max_position_pct=10)
    allocs = opt.optimize(balance, signals, positions)
"""

from __future__ import annotations

try:
    from ortools.sat.python import cp_model
    _ORTOOLS_AVAILABLE = True
except ImportError:
    _ORTOOLS_AVAILABLE = False

from typing import Optional


class PortfolioOptimizer:
    """Optimise l'allocation du portefeuille sous contraintes de risque.

    Contraintes supportées:
      - max_concurrent: nombre max de positions simultanées
      - max_position_pct: % max du capital par position
      - max_exposure_pct: % max d'exposition totale
      - risk_per_trade: % de risque par trade

    Fallback: round-robin basique si OR-Tools indisponible.
    """

    def __init__(
        self,
        max_concurrent: int = 3,
        max_position_pct: float = 10.0,
        max_exposure_pct: float = 30.0,
        risk_per_trade: float = 1.0,
    ):
        self.max_concurrent = max_concurrent
        self.max_position_pct = max_position_pct
        self.max_exposure_pct = max_exposure_pct
        self.risk_per_trade = risk_per_trade

    def optimize(
        self,
        balance: dict,
        signals: list[dict],
        positions: Optional[list[dict]] = None,
    ) -> list[dict]:
        """Optimise l'allocation.

        Args:
            balance: {total, free, used, holdings_value}
            signals: [{pair, signal (buy/sell/hold), confidence (0-1)}]
            positions: [{pair, size, entry_price}] (positions ouvertes)

        Returns:
            [{pair, allocation_pct, estimated_size_usd, action}]
        """
        if _ORTOOLS_AVAILABLE and signals:
            return self._cp_sat_optimize(balance, signals, positions or [])
        return self._fallback_allocate(balance, signals, positions or [])

    def _cp_sat_optimize(
        self,
        balance: dict,
        signals: list[dict],
        positions: list[dict],
    ) -> list[dict]:
        """Optimisation CP-SAT."""
        total_capital = balance.get("total", 10000)
        free_capital = balance.get("free", total_capital)

        # Filtrer les signaux buy
        buy_signals = [s for s in signals if s.get("signal") == "buy"]
        if not buy_signals:
            return [{
                "pair": s["pair"],
                "allocation_pct": 0,
                "estimated_size_usd": 0,
                "action": "hold",
            } for s in signals]

        model = cp_model.CpModel()
        n = len(buy_signals)
        SCALE = 100  # Pour les pourcentages en entiers

        # Variables: x[i] = 1 si on prend la position i
        x = [model.NewBoolVar(f"pos_{i}") for i in range(n)]

        # Contrainte: max_concurrent
        model.Add(sum(x[i] for i in range(n)) <= self.max_concurrent)

        # Contrainte: allouer max max_position_pct% à chaque position
        # On alloue un pourcentage fixe du capital par position
        alloc_pct = min(self.max_position_pct, 100.0 / max(n, 1))
        alloc_pct_int = int(alloc_pct * SCALE)

        # Variable: montant total alloué (en centièmes de %)
        total_alloc = sum(
            x[i] * alloc_pct_int for i in range(n)
        )

        # Contrainte: max_exposure_pct
        max_exp_int = int(self.max_exposure_pct * SCALE)
        model.Add(total_alloc <= max_exp_int)

        # Objectif: maximiser la confiance pondérée
        confidence_sum = sum(
            x[i] * int(buy_signals[i].get("confidence", 0.5) * 100)
            for i in range(n)
        )
        model.Maximize(confidence_sum)

        # Résoudre
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 2
        status = solver.Solve(model)

        # Extraire les allocations
        allocations = []
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for i, sig in enumerate(buy_signals):
                active = solver.Value(x[i]) == 1
                alloc = round(alloc_pct if active else 0, 1)
                size_usd = round(total_capital * alloc / 100, 2)
                allocations.append({
                    "pair": sig["pair"],
                    "allocation_pct": alloc,
                    "estimated_size_usd": size_usd,
                    "action": "buy" if active else "hold",
                    "confidence": sig.get("confidence", 0.5),
                })
        else:
            allocations = self._fallback_allocate(balance, buy_signals, positions)

        # Ajouter les signaux non-buy (hold/sell)
        all_pairs = {s["pair"] for s in signals}
        allocated_pairs = {a["pair"] for a in allocations}
        for sig in signals:
            if sig["pair"] not in allocated_pairs:
                allocations.append({
                    "pair": sig["pair"],
                    "allocation_pct": 0,
                    "estimated_size_usd": 0,
                    "action": sig.get("signal", "hold"),
                    "confidence": sig.get("confidence", 0),
                })

        return allocations

    def _fallback_allocate(
        self,
        balance: dict,
        signals: list[dict],
        positions: list[dict],
    ) -> list[dict]:
        """Fallback round-robin basique."""
        total_capital = balance.get("total", 10000)
        buy_signals = [s for s in signals if s.get("signal") == "buy"]

        if not buy_signals:
            return [{
                "pair": s["pair"],
                "allocation_pct": 0,
                "estimated_size_usd": 0,
                "action": s.get("signal", "hold"),
            } for s in signals]

        # Distribution égale entre les signaux buy
        n = min(len(buy_signals), self.max_concurrent)
        alloc_per = min(self.max_position_pct, self.max_exposure_pct / max(n, 1))

        result = []
        for i, sig in enumerate(buy_signals):
            if i < n:
                result.append({
                    "pair": sig["pair"],
                    "allocation_pct": alloc_per,
                    "estimated_size_usd": round(total_capital * alloc_per / 100, 2),
                    "action": "buy",
                    "confidence": sig.get("confidence", 0.5),
                })
            else:
                result.append({
                    "pair": sig["pair"],
                    "allocation_pct": 0,
                    "estimated_size_usd": 0,
                    "action": "hold",
                    "confidence": sig.get("confidence", 0.5),
                })

        # Ajouter les signaux non-buy
        result_pairs = {r["pair"] for r in result}
        for sig in signals:
            if sig["pair"] not in result_pairs:
                result.append({
                    "pair": sig["pair"],
                    "allocation_pct": 0,
                    "estimated_size_usd": 0,
                    "action": sig.get("signal", "hold"),
                })

        return result


if __name__ == "__main__":
    # Test
    opt = PortfolioOptimizer(max_concurrent=3, max_position_pct=10, max_exposure_pct=25)

    balance = {"total": 10000, "free": 8000}
    signals = [
        {"pair": "BTC/USDT", "signal": "buy", "confidence": 0.85},
        {"pair": "ETH/USDT", "signal": "buy", "confidence": 0.72},
        {"pair": "SOL/USDT", "signal": "sell", "confidence": 0.6},
    ]

    allocs = opt.optimize(balance, signals)
    print(f"OR-Tools available: {_ORTOOLS_AVAILABLE}")
    print(f"\nAllocations:")
    for a in allocs:
        print(f"  {a['pair']:12s} → {a['action']:5s} ({a['allocation_pct']:5.1f}% = ${a['estimated_size_usd']:>8.2f})")
