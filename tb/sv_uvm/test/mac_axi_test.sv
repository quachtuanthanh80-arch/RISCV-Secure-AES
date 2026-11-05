`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;

class mac_axi_test extends uvm_test;
    `uvm_component_utils(mac_axi_test)

    mac_env env;

    function new(string name = "mac_axi_test", uvm_component parent = null);
        super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
        super.build_phase(phase);
        env = mac_env::type_id::create("env", this);
    endfunction

    virtual task run_phase(uvm_phase phase);
        mac_random_seq seq;
        phase.raise_objection(this);
        `uvm_info("TEST_START", "Running mac_axi_test in xsim SV-UVM", UVM_LOW)

        seq = mac_random_seq::type_id::create("seq");
        seq.start(env.agent.sequencer);

        #200ns;
        `uvm_info("TEST_FINISH", "Completed mac_axi_test in xsim SV-UVM", UVM_LOW)
        phase.drop_objection(this);
    endtask

endclass
