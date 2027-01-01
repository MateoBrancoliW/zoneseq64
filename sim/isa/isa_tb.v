// Runs every instruction on the whole chip and compares with docs/info.md (see cases.py). Open isa.fst in GTKWave with isa.gtkw.
`timescale 1ns/1ps
`default_nettype none
`define E dut.e[0].u
module isa_tb;
  reg clk=0, rst_n=0; reg [7:0] ui_in=8'h02, uio_in=8'hFF; wire [7:0] uo_out, uio_out, uio_oe;
  always #8.333 clk = ~clk;
  tt_um_mateobrancoliw_zoneseq64 dut(.ui_in(ui_in),.uo_out(uo_out),.uio_in(uio_in),.uio_out(uio_out),.uio_oe(uio_oe),.ena(1'b1),.clk(clk),.rst_n(rst_n));

  // ---- shown as text in GTKWave ----
  reg [8*40-1:0] test_name=""; reg [8*24-1:0] text [0:31]; reg [8*24-1:0] instruction=""; reg [15:0] errors=0, checks=0; reg nohalt=0;
  wire running = dut.run[0] && !`E.halted;
  always @* instruction = running ? text[`E.pc[4:0]] : "";

  // ---- when each instruction started, in half-clock ticks ----
  integer cyc=0, t_at[0:1031], t_next[0:31], last=-1, pin_after[0:31], i, k;
  always @(negedge clk) begin
    cyc = cyc+1;
    if (`E.go) begin
      if (last>=0) begin if (t_next[last]<0) t_next[last] = 2*cyc+`E.phase; end
      last = `E.pc; if (t_at[last]<0) t_at[last] = 2*cyc+`E.phase;
    end
  end
  reg go_d=0; integer pc_d=0;
  always @(posedge clk) begin go_d <= `E.go; pc_d <= `E.pc; end
  always @(negedge clk) if (go_d && pin_after[pc_d]<0) pin_after[pc_d] = `E.pin;

  // ---- an edge on a pad must come exactly two clocks after its instruction starts ----
  reg [63:0] sel_got; integer sel_n; reg [15:0] lane[0:3];
  task watch_sel; integer b; begin
      for (b=0;b<4;b=b+1) lane[b]=0; sel_n=0;
      repeat (16) begin @(posedge dut.ph.sck); #1; for (b=0;b<4;b=b+1) lane[b]={lane[b][14:0],dut.ph.d[b]}; sel_n=sel_n+1; end
      sel_got={lane[3],lane[2],lane[1],lane[0]}; repeat (4) @(posedge clk);
  end endtask

  reg [15:0] p0,p1; reg [7:0] insel, init; reg [5:0] wt, wb; integer e0;
  task tx(input [7:0] b); begin dut.e[0].tf[dut.e[0].tw[1:0]] = b; dut.e[0].tw = dut.e[0].tw+1; end endtask
  task rxpop; begin dut.e[0].rr = dut.e[0].rr+1; end endtask
  task put(input integer a, input [15:0] w, input [8*24-1:0] t); begin dut.e[0].imem[a]=w; text[a]=t; end endtask
  task fail(input [8*40-1:0] what); begin errors=errors+1; $display("  FAIL  %0s: %0s", test_name, what); end endtask
  task chk(input [8*40-1:0] what, input integer got, input integer want); begin checks=checks+1;
      if (got!==want) begin errors=errors+1; $display("  FAIL  %0s: %0s is %0d, page says %0d", test_name, what, got, want); end end endtask
  task chk64(input [8*40-1:0] what, input [63:0] got, input [63:0] want); begin checks=checks+1;
      if (got!==want) begin errors=errors+1; $display("  FAIL  %0s: %0s is %h, page says %h", test_name, what, got, want); end end endtask
  task start_case(input integer n, input [8*40-1:0] name); begin
      dut.run=0; rst_n=0; ui_in=8'h02; repeat (2) @(negedge clk); rst_n=1; repeat (3) @(negedge clk);
      test_name=name; e0=errors; nohalt=0; p0=0; p1=0; insel=8'h43; init=0; sel_got=0; sel_n=0;
      for (i=0;i<32;i=i+1) begin t_at[i]=-1; t_next[i]=-1; pin_after[i]=-1; text[i]=""; end last=-1; end endtask
  task launch; begin
      dut.e[0].p0=p0; dut.e[0].p1=p1; dut.e[0].insel=insel; dut.e[0].init=init; dut.e[0].wt=wt; dut.e[0].wb=wb;
      for (i=1;i<5;i=i+1) dut.pad[i] = 8'h10 | (i-1);            // engine 0 pins 0 to 3 on uo[1] to uo[4]
      repeat (4) @(posedge clk); #1 dut.run=4'b0001; end endtask       // on a clock edge, as the real run register does
  task wait_end; integer n; begin n=0;
      if (nohalt) repeat (40) @(negedge clk);
      else begin while (!`E.halted && n<20000) begin @(negedge clk); n=n+1; end if (n>=20000) fail("never reached HALT"); end
      repeat (4) @(negedge clk); end endtask
  task end_case; begin $display("%s  %0s", errors==e0 ? "ok  " : "FAIL", test_name); dut.run=0; repeat (4) @(negedge clk); end endtask

  // ---- the host path: load a full program over SPI and compare it with program memory ----
  task spi_byte(input [7:0] b); integer j; for (j=7;j>=0;j=j-1) begin ui_in[2]=b[j]; #80 ui_in[0]=1; #80 ui_in[0]=0; end endtask
  task spi_load; reg [15:0] w; begin
      start_case(900, "program loads over SPI, all 4 engines"); instruction="";
      for (k=0;k<4;k=k+1) begin ui_in[1]=0; #200 spi_byte(8'h80|k); spi_byte(0);
          for (i=0;i<32;i=i+1) begin w=16'h1357*(i+1)+k; spi_byte(w[7:0]); spi_byte(w[15:8]); end #80 ui_in[1]=1; #200; end
      for (i=0;i<32;i=i+1) begin
          w=16'h1357*(i+1);   chk("engine 1 word", dut.e[0].imem[i], w); w=w+1; chk("engine 2 word", dut.e[1].imem[i], w);
          w=w+1; chk("engine 3 word", dut.e[2].imem[i], w); w=w+1; chk("engine 4 word", dut.e[3].imem[i], w); end
      end_case; end endtask
  // ---- an edge on a pad comes two clocks (4 ticks) after its instruction starts, on either clock edge ----
  realtime t_edge; integer seen_e; real lat;
  always @(uo_out[1]) begin t_edge=$realtime; seen_e=seen_e+1; end
  realtime t_go; always @(negedge clk) if (`E.go && `E.op==4) t_go = $realtime-8.333 + (`E.phase ? 8.333 : 0);
  task latency; begin
      start_case(901, "pin edges land 4 ticks after the start"); put(0,16'hE0F0|16'h0100,"NOP +1"); put(1,16'h8011,"SET 1 1"); put(2,16'hE0F0,"NOP"); put(3,16'hE070,"HALT");
      wt=63; wb=0; seen_e=0; launch; wait_end; lat=(t_edge-t_go)/8.333; chk("odd start: ticks to the pad", $rtoi(lat+0.5), 4); chk("one edge only", seen_e, 1); end_case;
      start_case(902, "pin edges, even start"); put(0,16'h8011,"SET 1 1"); put(1,16'hE0F0,"NOP"); put(2,16'hE070,"HALT");
      wt=63; wb=0; seen_e=0; launch; wait_end; lat=(t_edge-t_go)/8.333; chk("even start: ticks to the pad", $rtoi(lat+0.5), 4); chk("one edge only", seen_e, 1); end_case; end endtask

  initial begin
    $dumpfile("isa.fst"); $dumpvars(0, isa_tb);
    repeat (5) @(negedge clk);
`include "isa_cases.vh"
    latency; spi_load;
    $display("\n%0d checks, %0d wrong", checks, errors); if (errors==0) $display("ALL INSTRUCTIONS MATCH THE PAGE");
    $finish;
  end
endmodule
