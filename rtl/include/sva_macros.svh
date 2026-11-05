// ==============================================================================
// File: rtl/include/sva_macros.svh
// Description: Standard SVA error reporting macro for synthesizable / simulation
//              checkers compatible with Icarus Verilog and SystemVerilog simulators.
// ==============================================================================

`ifndef SVA_MACROS_SVH
`define SVA_MACROS_SVH

`ifndef SVA_FAIL
`define SVA_FAIL(msg) $fatal(1, "SVA-FAIL %s", msg)
`endif

`endif // SVA_MACROS_SVH
