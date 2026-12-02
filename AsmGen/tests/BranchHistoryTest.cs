using System.IO;
using System.Text;

namespace AsmGen
{
    public class BranchHistoryTest : IUarchTest
    {
        public string Prefix { get; private set; }

        public string Description { get; private set; }

        public string FunctionDefinitionParameters { get; private set; }

        public string GetFunctionCallParameters { get; private set; }

        public bool DivideTimeByCount { get; private set; }

        private int[] branchCounts;
        private int[] historyCounts;

        public BranchHistoryTest(int[] counts = null)
        {
            Prefix = "branchhist";
            Description = "Branch predictor pattern recognition";
            FunctionDefinitionParameters = "uint64_t iterations, uint32_t **arr, uint32_t arrLen";
            GetFunctionCallParameters = "structIterations";
            DivideTimeByCount = true;
            branchCounts = counts ?? new int[] { 1, 2, 4, 8, 16, 32, 64, 128, 256, 512 };
            historyCounts = new int[] { 2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 512, 600, 768, 1024, 1536,
              2048, 3072, 4096, 5120, 6144, 8192, 10240, 12288, 16384, 24567, 32768 };
        }

        public bool SupportsIsa(IUarchTest.ISA isa)
        {
            if (isa == IUarchTest.ISA.amd64) return true;
            if (isa == IUarchTest.ISA.aarch64) return true;
            if (isa == IUarchTest.ISA.mips64) return true;
            if (isa == IUarchTest.ISA.riscv) return true;
            return false;
        }

        public void GenerateAsm(StringBuilder sb, IUarchTest.ISA isa)
        {
            if (isa == IUarchTest.ISA.aarch64 || isa == IUarchTest.ISA.amd64)
                foreach (int n in branchCounts)
                    sb.AppendLine($"cnc_pattern {Prefix}{n}, {n}");
            if (isa == IUarchTest.ISA.mips64) GenerateMipsAsm(sb);
            if (isa == IUarchTest.ISA.riscv) GenerateRiscvAsm(sb);
        }

        public void GenerateMipsAsm(StringBuilder sb)
        {
            // Generate an array of branch history test functions, one for each branch count
            for (int i = 0; i < branchCounts.Length; i++)
            {
                // branchtestFunc(iterations, testArrToArr, historyLen)
                // r4 = iterations, r5 = array of pointers to pattern arrays for each branch, r6 = history length (length of each array)
                // temporary registers: r12-r20

                // write code here
                string functionLabel = Prefix + branchCounts[i];
                sb.AppendLine("\n" + functionLabel + ":");

                // r12 = branch index, r13 = index into pattern array
                sb.AppendLine("  move $r13, $r0");
                sb.AppendLine("  move $r18, $r0");
                sb.AppendLine("  move $r20, $r0");
                sb.AppendLine("  addi.d $r20, $r20, 1");

                string loopLabel = functionLabel + "_loop";
                sb.AppendLine("\n" + loopLabel + ":");
                sb.AppendLine("  move $r12, $r0"); // set branch index to zero

                // generate branch blocks
                for (int branchCount = 0; branchCount < branchCounts[i]; branchCount++)
                {
                    string jumpTarget = functionLabel + branchCounts[i] + "_zero" + branchCount;

                    // load the branch's pattern array
                    sb.AppendLine("  alsl.d $r14, $r12, $r0, 0x3");    // get offset into array in bytes, using r12 as array index.
                    sb.AppendLine("  add.d $r14, $r14, $r5");          // get address into r14
                    sb.AppendLine("  ld.d $r15, $r14, 0");             // r15 = base address of curent branch's target array
                    sb.AppendLine("  addi.d $r12, $r12, 1");            // next branch

                    // load element from pattern array indicating where we should branch
                    sb.AppendLine("  alsl.d $r16, $r13, $r0, 0x2");    // use r13 to index into pattern array
                    sb.AppendLine("  add.d $r16, $r16, $r15");         // r16 = address of element we want to load
                    sb.AppendLine("  ld.w $r17, $r16, 0");
                    sb.AppendLine($"  bnez $r17, {jumpTarget}");       // branch if 1
                    sb.AppendLine("  addi.d $r18, $r18, 1");
                    sb.AppendLine(jumpTarget + ":");
                }

                // increment w16, and basically cmov 0 -> w16 if w16 = list length
                // increment r13 (idx into pattern array)
                sb.AppendLine("  addi.d $r13, $r13, 1");
                sb.AppendLine("  sub.d $r19, $r6, $r13");    // r19 = history length - index
                sb.AppendLine("  maskeqz $r13, $r13, $r19"); // set index back to 0 to repeat pattern, if history length - index == 0
                sb.AppendLine("  sub.d $r4, $r4, $r20");            // decrement iteration count
                sb.AppendLine($"  bnez $r4, {loopLabel}");
                sb.AppendLine("  move $r4, $r18"); // return the count of NT branches for tracking RNG quality

                sb.AppendLine("  jr $r1");
            }
        }

        public void GenerateRiscvAsm(StringBuilder sb)
        {
            // Generate an array of branch history test functions, one for each branch count
            for (int i = 0; i < branchCounts.Length; i++)
            {
                // branchtestFunc(iterations, testArrToArr, historyLen)
                // a0 = iterations, a1 = array of pointers to pattern arrays for each branch, a2 = length of each array (history length)
                // t0-t7 temporary registers

                // write code here
                string functionLabel = Prefix + branchCounts[i];
                sb.AppendLine(".balign 128");
                sb.AppendLine(functionLabel + ":");
                // Work in byte offsets. RV64 psABI sign-extends uint32_t arguments.
                sb.AppendLine("  slli a2, a2, 32");
                sb.AppendLine("  srli a2, a2, 30");
                sb.AppendLine("  addi a2, a2, -4"); // last valid byte offset
                sb.AppendLine("  li t1, 0");
                sb.AppendLine("  li t6, 0");

                string loopLabel = functionLabel + "_loop";
                sb.AppendLine("\n" + loopLabel + ":");
                sb.AppendLine("  mv t2, a1"); // start of array of pointers to pattern arrays

                // generate branchCount blocks, each of which traverses its own array
                for (int branchCount = 0; branchCount < branchCounts[i]; branchCount++)
                {
                    string jumpTarget = functionLabel + branchCounts[i] + "_zero" + branchCount;

                    // load the branch's pattern array (a1 -> ptr -> array)
                    sb.AppendLine("  ld t3, (t2)");            // load pointer to array

                    // t3 = base address of branch's array
                    sb.AppendLine("  add t4, t1, t3");
                    sb.AppendLine("  lw t5, (t4)");    // should have 1 or 0
                    sb.AppendLine("  addi t2, t2, 8"); // next branch
                    sb.AppendLine($"  beq t5, x0, {jumpTarget}");
                    sb.AppendLine("  addi t6, t6, 1");  // dummy increment to track not-taken/taken branch ratio
                    sb.AppendLine(jumpTarget + ":");
                }

                // Compare the old offset while the independent add computes its successor.
                sb.AppendLine("  sltu t0, t1, a2");
                sb.AppendLine("  neg t0, t0");
                sb.AppendLine("  addi t1, t1, 4");
                sb.AppendLine("  and t1, t1, t0");

                // decrement iteration count
                sb.AppendLine("  addi a0, a0, -1");
                sb.AppendLine($"  bne a0, x0, {loopLabel}");
                sb.AppendLine("  mv a0, t6");
                sb.AppendLine("  ret");
            }
        }

        public void GenerateTestBlock(StringBuilder sb, IUarchTest.ISA isa)
        {
            sb.AppendLine("  if (argc > 1 && strcmp(test_name, \"" + Prefix + "\") == 0) {");
            sb.AppendLine("    printf(\"" + Description + ":\\n\");");
            GenerateCommonTestBlock(sb);
            sb.AppendLine("  }\n");
        }

        public void GenerateAsmGlobalLines(StringBuilder sb)
        {
            for (int i = 0; i < branchCounts.Length; i++)
                sb.AppendLine(".global " + Prefix + branchCounts[i]);
        }

        // kinda hack this to put in initialization code we need
        public void GenerateExternLines(StringBuilder sb)
        {
            for (int i = 0; i < branchCounts.Length; i++)
                sb.AppendLine("extern uint64_t " + Prefix + branchCounts[i] + $"({FunctionDefinitionParameters}) __attribute((sysv_abi));");

            GenerateInitializationCode(sb, true);

            string gccFunction = File.ReadAllText(Path.Combine(Program.DataFilesDir, "GccBranchHistFunction.c"));
            sb.AppendLine(gccFunction);
        }

        public void GenerateInitializationCode(StringBuilder sb, bool gcc)
        {
            sb.AppendLine($"uint32_t maxBranchCount = {branchCounts.Length};");
            sb.Append($"uint32_t branchCounts[{branchCounts.Length}] = ");
            sb.Append("{  " + branchCounts[0]);
            for (int i = 1; i < branchCounts.Length; i++) sb.Append(", " + branchCounts[i]);
            sb.AppendLine(" };");
            sb.Append($"uint32_t branchHistoryLengths[{historyCounts.Length}] = ");
            sb.Append("{  " + historyCounts[0]);
            for (int i = 1; i < historyCounts.Length; i++) sb.Append(", " + historyCounts[i]);
            sb.AppendLine(" };");

            if (gcc) sb.AppendLine($"uint64_t (__attribute((sysv_abi)) *branchtestFuncArr[{branchCounts.Length}])(uint64_t iterations, uint32_t **arr, uint32_t arrLen);");
            else sb.AppendLine($"uint64_t (*branchtestFuncArr[{branchCounts.Length}])(uint64_t iterations, uint32_t **arr, uint32_t arrLen);");

            sb.AppendLine("void initializeBranchHistFuncArr() {");
            for (int i = 0; i < branchCounts.Length; i++)
            {
                sb.AppendLine($"  branchtestFuncArr[{i}] = {Prefix + branchCounts[i]};");
            }

            sb.AppendLine("}");
        }

        public void GenerateCommonTestBlock(StringBuilder sb)
        {
            string branchhistMain = File.ReadAllText(Path.Combine(Program.DataFilesDir, "BranchhistTestBlock.c"));
            sb.AppendLine(branchhistMain);
        }
    }
}
