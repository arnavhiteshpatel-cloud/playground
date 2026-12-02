import Foundation
import AestheticaCore

// Compile-time probe: a client importing Foundation + AestheticaCore must resolve contract type
// names unambiguously (Foundation also declares `Measurement<UnitType>`).
private func shadowingProbe(_ m: [FaceMeasurement]) -> FaceMeasurement? { m.first }
