`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class mac_env extends uvm_env;
    `uvm_component_utils(mac_env)

    axil_agent     agent;
    mac_scoreboard scoreboard;
    mac_coverage   coverage;

    function new(string name = "mac_env", uvm_component parent = null);
        super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
        super.build_phase(phase);
        agent      = axil_agent::type_id::create("agent", this);
        scoreboard = mac_scoreboard::type_id::create("scoreboard", this);
        coverage   = mac_coverage::type_id::create("coverage", this);
    endfunction

    virtual function void connect_phase(uvm_phase phase);
        super.connect_phase(phase);
        agent.monitor.ap.connect(scoreboard.item_export);
        agent.monitor.ap.connect(coverage.analysis_export);
    endfunction

endclass
